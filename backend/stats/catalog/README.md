# Channel suggestions

The YouTube seed is adapted from **Manoel Horta Ribeiro and Robert West (2021), [YouNiverse: Large-Scale Channel and Video Metadata from English-Speaking YouTube](https://ojs.aaai.org/index.php/ICWSM/article/view/18125)**, Proceedings of the International AAAI Conference on Web and Social Media, 15. [Zenodo release 4650046](https://doi.org/10.5281/zenodo.4650046) · [EPFL documentation](https://github.com/epfl-dlab/YouNiverse).

The dataset and the adapted TSV are [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Retain this attribution, the license link and a description of changes when sharing the catalog. The authors have not endorsed these suggestions.

## What changed

From the historical English-language channel sample, retain valid IDs with a recorded category and numeric subscriber count. Rank by recorded subscribers descending, break ties by ID, take 10,000 distinct IDs and keep only ID and category. There are no comments, titles, images, names or user histories here. The ranking describes this dataset through 2019. Expect gaps and changes in channel focus.

The lookup key is provider plus stable channel ID. Only YouTube is supplied. To support another provider, keep a separate source file, source attribution and mapping to the shared groups. ChannelVault reads the catalog locally. Review updates in Git and ship them with the application image.

## Rebuild from the repository root

```bash
dir=$(mktemp -d) &&
curl -fsSL https://zenodo.org/records/4650046/files/df_channels_en.tsv.gz -o "$dir/channels.gz" &&
python3 tools/build_channel_catalog.py < "$dir/channels.gz" > "$dir/youtube.tsv" &&
cmp "$dir/youtube.tsv" backend/stats/catalog/youtube.tsv
```

The builder pins the source SHA-256. The original file also matched Zenodo's MD5 aa4d90892aeaae40089b5825c87607c8. Review provenance and licensing before changing the pinned source.
