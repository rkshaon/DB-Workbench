# UI Guidelines

## Product feel
A focused desktop database utility: clear, compact, information-dense where useful, and conservative around risky operations. Prioritize clarity over decorative visuals.

## Core UX principles
- Make source and target identities unmistakable.
- Visually distinguish read-only source operations from target-changing operations.
- Show the selected database, host, and role in context before execution.
- Use explicit labels for estimated versus exact values and show when they were collected.
- Explain permission failures and unsupported features in actionable language.
- Show progress, current table/batch, committed counts, cancellation state, and partial outcomes.
- Do not imply a cancelled job rolled back already committed batches.
- Avoid blocking dialogs for routine status; reserve confirmation dialogs for meaningful risk.

## Risky workflows
For schema application and any future maintenance operation, show the affected objects and planned actions before confirmation. Confirmation must identify the target database, not just say "Are you sure?". Destructive maintenance remains unavailable until separately specified and approved.

## Accessibility and consistency
Use consistent navigation, keyboard support, readable contrast, sensible tab order, and clear focus states. Keep long-running work cancellable where safe. Avoid unnecessary nested dialogs and oversized empty cards.
