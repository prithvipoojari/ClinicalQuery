import hashlib
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import urlopen
from zipfile import ZipFile

from clinicalquery.data import TABLE_COLUMNS, load_synthea

ARCHIVE = "synthea_sample_data_csv_apr2020.zip"
URL = f"https://synthetichealth.github.io/synthea-sample-data/downloads/{ARCHIVE}"
SHA256 = "4194b18c11eaedcf0d5d5dd448d8ac9661f14381e2ef9f109215dc42266cd38a"


def load_sample(database: Path) -> dict[str, int] | None:
    """Create the sample database if it does not exist."""
    if database.is_file():
        return None

    database.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=database.parent) as directory:
        work = Path(directory)
        archive = database.parent / ARCHIVE
        if not archive.is_file():
            archive = work / ARCHIVE
            with urlopen(URL, timeout=45) as response, archive.open("wb") as destination:
                shutil.copyfileobj(response, destination)
        with archive.open("rb") as source:
            if hashlib.file_digest(source, "sha256").hexdigest() != SHA256:
                raise ValueError(f"Synthea archive checksum mismatch for {archive}")
        with ZipFile(archive) as package:
            for table in TABLE_COLUMNS:
                with (
                    package.open(f"csv/{table}.csv") as source,
                    (work / f"{table}.csv").open("wb") as destination,
                ):
                    shutil.copyfileobj(source, destination)
        return load_synthea(work, database)
