# Skill: PySide6 Desktop UI

## Use when
Working on Qt Widgets, desktop navigation, dialogs, forms, progress views, or UI tests.

## Rules
- Read AGENTS.md and the relevant architecture/UI docs first.
- Inspect the current widget patterns before adding new ones.
- Keep the GUI thread free of blocking database, filesystem, or network work.
- Use Qt signals/slots for worker-to-UI communication.
- Give workers clear ownership of their database connections; never share live SQLAlchemy sessions across threads.
- Ensure cancellation and worker shutdown do not leave dangling threads or misleading UI states.
- Validate inputs and display actionable errors without leaking secrets.
- Prefer existing widgets and minimal changes over introducing a design system prematurely.

## Verification
Add focused pytest-qt tests for user-visible behavior, validation, progress, cancellation presentation, and error handling. Run only commands verified in the repository.
