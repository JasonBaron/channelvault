"""
Functionality:
- Handle json zip file based backup
- create backup
- restore backup
"""

import json
import os
import re
import zipfile
from datetime import datetime

from common.src.env_settings import EnvironmentSettings
from common.src.es_connect import ElasticWrap, IndexPaginate
from common.src.file_paths import child_path
from common.src.helper import get_mapping, ignore_filelist
from task.models import CustomPeriodicTask
from task.src.job_log import record

MEMBER = re.compile(r"es_[A-Za-z0-9_-]+\.json")


def _validate_bulk(stream, allowed):
    """Read through the CRC and check action/document pairs before reset."""
    count = 0
    for raw in stream:
        if not raw.strip():
            continue
        action = json.loads(raw.decode("utf-8"))
        if not isinstance(action, dict) or set(action) != {"index"}:
            raise ValueError("Expected backup index action")
        meta = action["index"]
        if not isinstance(meta, dict) or meta.get("_index") not in allowed:
            raise ValueError("Unknown backup index")
        source = next(stream, b"")
        if not source.endswith(b"\n") or not isinstance(
            json.loads(source.decode("utf-8")), dict
        ):
            raise ValueError("Expected backup document")
        count += 1
    return count


class ElasticBackup:
    """dump index to nd-json files for later bulk import"""

    INDEX_SIZE_CONF = {
        "comment": 100,
        "subtitle": 10000,
    }
    CACHE_DIR = EnvironmentSettings.CACHE_DIR
    BACKUP_DIR = os.path.join(CACHE_DIR, "backup")

    def __init__(self, reason=False, task=False) -> None:
        self.timestamp = datetime.now().strftime("%Y%m%d")
        self.index_config = get_mapping()
        self.reason = reason
        self.task = task

    def _archive_path(self, filename):
        """Accept current and legacy backup names."""
        if not isinstance(filename, str) or not re.fullmatch(
            r"ta_backup-[0-9]{8}(?:-[A-Za-z0-9_]+)?\.zip", filename
        ):
            raise ValueError("Invalid backup filename")
        return str(child_path(self.CACHE_DIR, "backup", filename))

    def backup_all_indexes(self):
        """backup all indexes, add reason to init"""
        print("backup all indexes")
        if not self.reason:
            raise ValueError("missing backup reason in ElasticBackup")

        if self.task:
            self.task.send_progress(["Scanning your index."])
        for index in self.index_config:
            index_name = index["index_name"]
            print(f"backup: export in progress for {index_name}")
            if not self.index_exists(index_name):
                record(self.task, "absent", index=index_name)
                print(f"skip backup for not yet existing index {index_name}")
                continue

            self.backup_index(index_name)

        if self.task:
            self.task.send_progress(["Compress files to zip archive."])
        record(self.task, "compress")
        self.zip_it()
        if self.reason == "auto":
            self.rotate_backup()

    def backup_index(self, index_name):
        """export all documents of a single index"""
        paginate_kwargs = {
            "data": {"query": {"match_all": {}}},
            "keep_source": True,
            "callback": BackupCallback,
            "task": self.task,
            "total": self._get_total(index_name),
            "timeout": 30,
        }

        if size_overwrite := self.INDEX_SIZE_CONF.get(index_name):
            paginate_kwargs.update({"size": size_overwrite})

        paginate = IndexPaginate(f"ta_{index_name}", **paginate_kwargs)
        record(self.task, "export", index=index_name)
        exported = paginate.get_results()
        record(self.task, "exported", index=index_name, count=len(exported))

    @staticmethod
    def _get_total(index_name):
        """get total documents in index"""
        path = f"ta_{index_name}/_count"
        response, _ = ElasticWrap(path).get()

        return response.get("count")

    def zip_it(self):
        """pack it up into single zip file"""
        file_name = f"ta_backup-{self.timestamp}-{self.reason}.zip"

        to_backup = []
        for file in os.listdir(self.BACKUP_DIR):
            if MEMBER.fullmatch(file):
                to_backup.append(child_path(self.CACHE_DIR, "backup", file))

        backup_file = self._archive_path(file_name)

        comp = zipfile.ZIP_DEFLATED
        with zipfile.ZipFile(backup_file, "w", compression=comp) as zip_f:
            for part in to_backup:
                zip_f.write(part, os.path.basename(part))
        try:
            size = os.path.getsize(backup_file)
        except OSError:
            size = None
        record(
            self.task,
            "backup",
            filename=file_name,
            size=size,
            count=len(to_backup),
        )

        # cleanup
        for backup_file in to_backup:
            os.remove(backup_file)

    def get_all_backup_files(self):
        """build all available backup files for view"""
        all_backup_files = ignore_filelist(os.listdir(self.BACKUP_DIR))
        all_available_backups = [
            i
            for i in all_backup_files
            if i.startswith("ta_") and i.endswith(".zip")
        ]
        all_available_backups.sort(reverse=True)

        backup_dicts = []
        for filename in all_available_backups:
            data = self.build_backup_file_data(filename)
            if data:
                backup_dicts.append(data)

        return backup_dicts

    def build_backup_file_data(self, filename):
        """build metadata of single backup file"""
        try:
            file_path = self._archive_path(filename)
        except ValueError:
            return False
        if not os.path.isfile(file_path):
            return False

        file_split = filename.split("-")
        if len(file_split) == 2:
            timestamp = file_split[1].strip(".zip")
            reason = False
        elif len(file_split) == 3:
            timestamp = file_split[1]
            reason = file_split[2].strip(".zip")
        else:
            raise ValueError

        data = {
            "filename": filename,
            "file_path": file_path,
            "file_size": os.path.getsize(file_path),
            "timestamp": timestamp,
            "reason": reason,
        }

        return data

    def restore(self, filename, reset=None):
        """Validate archive members before resetting. Never extract to disk."""
        allowed = {"ta_" + item["index_name"] for item in self.index_config}
        with zipfile.ZipFile(self._archive_path(filename)) as archive:
            names = sorted(archive.namelist())
            if (
                not names
                or len(names) != len(set(names))
                or not all(MEMBER.fullmatch(name) for name in names)
            ):
                raise ValueError("Invalid backup contents")
            records = 0
            for name in names:
                with archive.open(name) as stream:
                    records += _validate_bulk(stream, allowed)
            if not records:
                raise ValueError("Backup contains no records")
            if reset:
                reset()
            for idx, name in enumerate(names):
                if self.task:
                    self._notify_restore(idx, name, len(names))
                data = archive.read(name).decode("utf-8")
                if data.strip():
                    result, status = ElasticWrap("_bulk").post(
                        data=data, ndjson=True
                    )
                    if status != 200 or result.get("errors"):
                        raise ValueError("Backup restore failed")

    def _notify_restore(self, idx, json_f, total_files):
        """notify restore progress"""
        message = [f"Restore index from json backup file {json_f}."]
        progress = (idx + 1) / total_files
        self.task.send_progress(message_lines=message, progress=progress)

    @staticmethod
    def index_exists(index_name):
        """check if index already exists to skip"""
        _, status_code = ElasticWrap(f"ta_{index_name}").get()
        exists = status_code == 200

        return exists

    def rotate_backup(self):
        """delete old backups if needed"""
        try:
            task = CustomPeriodicTask.objects.get(name="run_backup")
        except CustomPeriodicTask.DoesNotExist:
            return

        rotate = task.task_config.get("rotate")
        if not rotate:
            return

        all_backup_files = self.get_all_backup_files()
        auto = [i for i in all_backup_files if i["reason"] == "auto"]

        if len(auto) <= rotate:
            print("no backup files to rotate")
            return

        all_to_delete = auto[rotate:]
        for to_delete in all_to_delete:
            self.delete_file(to_delete["filename"])

    def delete_file(self, filename):
        """delete backup file"""
        try:
            file_path = self._archive_path(filename)
        except ValueError:
            return False
        if not os.path.isfile(file_path):
            print(f"backup file not found: {filename}")
            return False

        print(f"remove old backup file: {file_path}")
        os.remove(file_path)

        return file_path


class BackupCallback:
    """handle backup ndjson writer as callback for IndexPaginate"""

    def __init__(self, source, index_name, counter=0):
        self.source = source
        self.index_name = index_name
        self.counter = counter
        self.timestamp = datetime.now().strftime("%Y%m%d")
        self.cache_dir = EnvironmentSettings.CACHE_DIR

    def run(self):
        """run the junk task"""
        file_content = self._build_bulk()
        self._write_es_json(file_content)

    def _build_bulk(self):
        """build bulk query data from all_results"""
        bulk_list = []

        for document in self.source:
            document_id = document["_id"]
            es_index = re.sub(r"_v\d+$", "", document["_index"])  # remove _v
            action = {"index": {"_index": es_index, "_id": document_id}}
            source = document["_source"]
            bulk_list.append(json.dumps(action))
            bulk_list.append(json.dumps(source))

        # add last newline
        bulk_list.append("\n")
        file_content = "\n".join(bulk_list)

        return file_content

    def _write_es_json(self, file_content):
        """write nd-json file for es _bulk API to disk"""
        index = self.index_name.lstrip("ta_")
        file_name = f"es_{index}-{self.timestamp}-{self.counter}.json"
        file_path = child_path(self.cache_dir, "backup", file_name)
        with open(file_path, "a+", encoding="utf-8") as f:
            f.write(file_content)
