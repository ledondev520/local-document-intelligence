import resource
import sys

from pypdf import PdfReader


def main():
    try:
        seconds = int(sys.argv[3]) if len(sys.argv) > 3 else 60
        resource.setrlimit(resource.RLIMIT_CPU, (seconds, seconds + 5))
        reader = PdfReader(sys.argv[1], strict=True)
        if reader.is_encrypted or not 0 < len(reader.pages) <= int(sys.argv[2]):
            return 1
        return 0
    except Exception:
        return 1


if __name__ == "__main__":
    sys.exit(main())
