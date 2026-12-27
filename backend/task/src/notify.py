"""send notifications using apprise"""

import apprise
from common.src.credentials import reveal, seal
from common.src.es_connect import ElasticWrap
from django.utils.crypto import salted_hmac
from rest_framework.exceptions import APIException
from task.src.task_config import TASK_CONFIG
from task.src.task_manager import TaskManager


class Notifications:
    """store notifications in ES"""

    GET_PATH = "ta_config/_doc/notify"

    def __init__(self, task_name: str):
        self.task_name = task_name

    def send(self, task_id: str, task_title: str) -> None:
        """send notifications"""
        apobj = apprise.Apprise()
        urls: list[str] = self.get_urls()
        if not urls:
            return

        title, body = self._build_message(task_id, task_title)

        if not body:
            return

        for url in urls:
            apobj.add(url)

        apobj.notify(body=body, title=title)

    def test(self, url) -> tuple[bool, str]:
        """send test notification"""
        try:
            apobj = apprise.Apprise()

            if not apobj.add(url):
                success = False
                message = "Invalid notification URL format."
                return success, message

            title = f"[TA] {self.task_name} process ended with SUCCESS"
            body = "This is a test notification. Task completed successfully."

            result = apobj.notify(body=body, title=title)

            if result:
                success = True
                message = "Test notification sent successfully"
                return success, message

            success = False
            message = (
                "Notification failed. "
                "Please check container logs for more information."
            )
            return success, message

        except Exception:  # pylint: disable=broad-exception-caught
            return (
                False,
                "Could not send the notification. Check the destination.",
            )

    def _build_message(
        self, task_id: str, task_title: str
    ) -> tuple[str, str | None]:
        """build message to send notification"""
        task = TaskManager().get_task(task_id)
        status = task.get("status")
        title: str = f"[TA] {task_title} process ended with {status}"
        body: str | None = task.get("result")

        return title, body

    def get_urls(self) -> list[str]:
        """get stored urls for task"""
        response, code = ElasticWrap(self.GET_PATH).get(print_error=False)
        if not code == 200:
            return []

        return [
            reveal(slot(self.task_name), value)
            for value in response["_source"].get(self.task_name, [])
        ]

    def add_url(self, url):
        doc = notification_document()
        entries = doc["_source"].setdefault(self.task_name, [])
        name = slot(self.task_name)
        if any(reveal(name, value) == url for value in entries):
            return
        entries.append(seal(name, url))
        save_notifications(doc)

    def remove_url(self, url):
        doc = notification_document()
        entries = doc["_source"].get(self.task_name, [])
        for value in entries:
            if (
                reference(self.task_name, value) == url
                or reveal(slot(self.task_name), value) == url
            ):
                entries.remove(value)
                if not entries:
                    del doc["_source"][self.task_name]
                save_notifications(doc)
                break

    def remove_task(self):
        doc = notification_document()
        if doc["_source"].pop(self.task_name, None) is not None:
            save_notifications(doc)


def slot(task):
    return "apprise:" + task


def reference(task, value):
    """Opaque, task-specific handle for deletion, including legacy URLs."""
    digest = salted_hmac(slot(task), value, algorithm="sha256").hexdigest()
    return "Destination " + digest[:24]


def notification_document():
    response, code = ElasticWrap(Notifications.GET_PATH).get(print_error=False)
    if code == 404 and response.get("found") is False:
        return {"_source": {}}
    if code != 200 or "_source" not in response:
        raise APIException("Cannot read notifications.")
    return response


def save_notifications(doc):
    """Condition writes on the revision read before editing the list."""
    groups = doc["_source"]
    if "_seq_no" in doc:
        path = (
            f"ta_config/_update/notify?if_seq_no={doc['_seq_no']}"
            f"&if_primary_term={doc['_primary_term']}"
        )
        data = {
            "script": {
                "source": "ctx._source.clear(); "
                "ctx._source.putAll(params.groups)",
                "params": {"groups": groups},
            }
        }
    else:
        path = "ta_config/_create/notify"
        data = groups
    _, code = ElasticWrap(path).post(data, print_error=False)
    if code not in (200, 201):
        raise APIException("Cannot save notifications. Reload and try again.")


def get_all_notifications():
    groups = notification_document()["_source"]
    return {
        task: {
            "urls": [reference(task, v) for v in entries],
            "title": TASK_CONFIG[task]["title"],
        }
        for task, entries in groups.items()
        if task in TASK_CONFIG
    }
