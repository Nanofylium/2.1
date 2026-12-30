import sys

if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--servidor":
        from app.servidor import principal
        sys.exit(principal(sys.argv[2]))
    from app.main import principal
    principal()
