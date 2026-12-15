"""Build an independent Static Web App bundle for a specified Function App origin."""
import argparse
from pathlib import Path
import re
from zipfile import ZipFile, ZIP_DEFLATED


def build(origin, output):
    if not re.fullmatch(r"https://[a-zA-Z0-9.-]+", origin):
        raise ValueError("Supply the HTTPS Function App origin without a path, key, or trailing slash.")
    source = Path(__file__).resolve().parents[1] / "frontend"
    output = output.resolve()
    if output.is_relative_to(source):
        raise ValueError("Write the archive outside frontend.")
    output.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(output, "w", compression=ZIP_DEFLATED) as archive:
        for path in sorted(source.rglob("*")):
            if not path.is_file():
                continue
            name = path.relative_to(source).as_posix()
            if any(part.startswith(".") for part in Path(name).parts) or path.suffix.lower() in {".zip", ".py", ".env"}:
                raise ValueError(f"Unexpected frontend file: {name}")
            if name == "account.js":
                code, count = re.subn(r'https://[a-z0-9.-]+\.azurewebsites\.net/api"', origin+'/api"', path.read_text())
                if count != 1:
                    raise ValueError("Expected one Function App URL")
                archive.writestr(name, code)
            else:
                archive.write(path, name)
    with ZipFile(output) as archive:
        required = {"index.html", "account-auth.html", "staticwebapp.config.json", "account.js",
                    "builder.html", "knowledge.html", "my-posters.html", "users.html"}
        if not required.issubset(archive.namelist()) or archive.testzip() is not None:
            raise RuntimeError("Invalid frontend package")
    print(f"Static site ready at {output} for {origin}/api")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api-origin", required=True)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    build(args.api_origin, args.output)
