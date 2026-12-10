"""Extract plain text in a short-lived, memory/CPU-bounded subprocess."""

import io
import resource
import sys


def main():
    resource.setrlimit(resource.RLIMIT_AS, (256 * 1024**2, 256 * 1024**2))
    resource.setrlimit(resource.RLIMIT_CPU, (4, 4))
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(sys.stdin.buffer.read(1_000_001)), strict=True)
    if reader.is_encrypted or not 1 <= len(reader.pages) <= 8:
        return 1
    for page in reader.pages:
        print(page.extract_text()[:12000])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
