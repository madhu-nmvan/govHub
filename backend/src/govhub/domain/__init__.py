"""Domain facts shared by both services.

Imports `govhub.core` and nothing else — never `govhub.engine` or
`govhub.workspace`. That one-way rule is what stops the two services growing
an import back into each other, which is how they ended up duplicating the
team catalogue and reading each other's files by absolute path.
"""
