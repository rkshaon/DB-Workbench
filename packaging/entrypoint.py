"""PyInstaller entrypoint for the packaged DB Workbench application."""

from db_workbench.app import main

if __name__ == "__main__":
    raise SystemExit(main())
