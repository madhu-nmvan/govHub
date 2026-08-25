# Archive

Reference material that the running application does not import.

## prototype/

The static HTML/JS predecessor this product was rebuilt from. It is kept
because it is the origin of the visual language and several behaviours were
transcribed from it, so it is worth being able to diff against.

It is NOT dead weight that was safe to delete: five of its stylesheets
(`dashboard.css`, `design-brand.css`, `design-eds.css`, `frontend-shell.css`,
`operations.css`) were still being imported by the app shell through
`../../../prototype/*.css?url` right up until the restructure. Those five now
live with the code that uses them, in
`frontend/src/shared/theme/vendor/`. Everything remaining here is genuinely
unreferenced — verified by search, not assumed.
