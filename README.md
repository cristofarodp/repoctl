# repoctl
Python 3.12+; recent GitHub CLI (with `api --slurp`), Git, and a GitHub plan supporting the requested repository features (e.g. Pro for personal private repositories or Team for organization private repositories). Install using pipx (see below). Authenticate with `gh auth login`; configure Git author name/email. Use an account with repository administration and Actions secrets/variables permissions. No live GitHub calls were tested.

## Installation (macOS)

```bash
brew install pipx
pipx ensurepath
```

Open a new terminal, then from the extracted repoctl directory (containing pyproject.toml):

```bash
pipx install .
repoctl --help
```

Install GitHub CLI and Git if needed (`brew install gh git`), and authenticate with `gh auth login`.
For a later version, run `pipx install --force .` from the new extracted directory.
Uninstall with `pipx uninstall repoctl`. The example templates remain in the extracted directory; use absolute paths when invoking them elsewhere.
For development without pipx, use a virtual environment and `python -m pip install .`.

## Usage
```
repoctl create my-project --template example.tar.gz --secrets secrets.env
repoctl export my-project --output exported.tar.gz
repoctl plan my-project --template example.tar.gz
repoctl apply my-project --template example.tar.gz --secrets secrets.env
repoctl verify my-project --template example.tar.gz
```
Copy secrets.env.example to a private file outside repository content, fill values, and restrict file permissions. Dotenv supports quoted multiline values; interpolation is disabled. All declared variables and secrets must be supplied on create/apply. Do not place secrets in template content or variables. Use trusted templates only.

Build a template with `tar -czf example.tar.gz -C example manifest.json config repository`.

## Semantics and limitations
- Create makes a private repository, initializes main, and pushes a single initial commit. Existing repositories are not overwritten. Apply changes configuration only, not source files. Export captures default-branch content, not history or other refs. GitHub archive behavior applies (e.g. submodules/LFS). Symlinks are rejected.
- Actions are disabled during apply/create, restored on success (enabled for new repositories). Failures are not rolled back; inspect partial state, then use apply to resume configuration. If the initial push failed, seed main manually first. Do not run concurrent provisioning or allow collaborators to edit settings during provisioning.
- Rulesets are matched by name. Extra rulesets, environments, variables and secrets are preserved; custom deployment policies inside managed environments are reconciled exactly, including removal. Plan reports managed differences, not a full operation-by-operation preview; secrets are always rewritten on apply. Verify checks names only for secrets, not values; variable values are checked only when a dotenv file is supplied, and does not verify source content or Actions permissions. API normalization can produce verification differences; inspect before enabling Actions.
- Export supports the repository settings listed in the code, branch/tag rulesets, environment deployment branch/tag policies, Actions secret and variable names (no values). It does not export collaborators, environment reviewers/timers, Actions permission policies, legacy branch protections or integration credentials. Ruleset actor/integration IDs are preserved and may require remapping. Public exports must be changed to private before use.
- Example assumes main, v* release tags, repository administrator role ID 5, and a required check named build. Verify the bypass actor and check context in your repository. The example CI is a placeholder, not real build validation; deployment does nothing. Replace both before production. For a real deployment, keep credentials environment-scoped and verify tag ancestry against main. No deployment-user allowlist is implemented in the placeholder.
- Initial content is pushed before protection is installed, with Actions disabled. GitHub API operations are not transactional. Review exported content and configuration before sharing archives.

### Remote GitHub templates

All commands accepting `--template` also accept `OWNER/REPO[@REF]:DIRECTORY`.
For example:

```bash
repoctl create my-project --template 'myorg/templates@v1.0:java-repo' --secrets secrets.env
repoctl plan my-project --template 'myorg/templates:java-repo'
```

Omitting `@REF` selects `main`. Branches, tags and commit SHAs are supported;
nested directories are allowed. Each directory contains the same layout as a
local archive (config/, repository/, and optional manifest.json). The source
may be a private organization repository accessible to `gh auth login`; the
destination may be a personal or organization repository. The ref
is resolved to a commit SHA, logged, and downloaded via the authenticated API.
The entire source archive is downloaded and safely extracted into temporary
storage, then only the requested directory is used. Existing local archives
retain precedence. Use trusted templates: their workflows become executable
code in the destination. Prefer a commit SHA for immutable version pinning.

### Export formats

```bash
repoctl export my-project --output java-repo.tar.gz
repoctl export my-project --format directory --output ./templates/java-repo
```

The default format is `tarball`; `--format tarball` is also accepted. Both
formats contain only manifest.json, config/ and repository/. Directory output
can be committed directly into a central templates repository. Missing parent
directories are created; an existing destination is rejected in either format
to avoid overwriting files. Secret values are never retrieved by export; variable values are not written to the export.
Local directory input is not supported; use a local archive or remote template.

### Repository ownership

All commands accept `OWNER/REPO` or a bare `REPO` (the authenticated user's account).

```bash
repoctl create myorg/new-project --template 'myorg/templates@v1.0:java-repo' --secrets secrets.env
repoctl export myorg/existing-project --format directory --output templates/java-repo
```

Creation uses the personal or organization API endpoint as appropriate. Creating
in another person's personal account requires authenticating as that person;
existing repositories in other accounts can be managed if permissions permit.
Organization policies, inherited rulesets, SSO, token permissions and plan limits
may prevent provisioning. Inherited rulesets are not exported or modified.
Review organization-specific bypass actor IDs before applying a template elsewhere.
Private destinations remain required for create/apply.

## Source layout (0.2.0)

The installable package lives in `src/repoctl/`: `cli.py` handles argument
parsing and dispatch; `github.py` wraps gh/git subprocesses and ownership;
`files.py` handles JSON and safe archive extraction; `templates.py` resolves
template sources and output formats; `config.py` validates and compares
configuration; `state.py` reads and applies GitHub configuration;
`exporter.py` exports repositories; `provision.py` orchestrates create/apply.
Run `python -m unittest discover -s tests -v` after installing the package
in a development environment. `python -m repoctl` is also supported.

## Variable values and dotenv files (v0.3.0)

`variables.json` now uses lists of names, just like `secrets.json`:

```json
{"repository":["BUILD_CONFIGURATION"],"environments":{"production":["DEPLOY_HOST"]}}
```

Supply values in the same dotenv file as secrets. `--env-file` is the preferred
flag; `--secrets` remains an alias. Create/apply require all declared values
(nonempty for secrets). Plan/verify accept an optional `--env-file`; without it
only variable names are checked. Secret values cannot be compared. Export
includes names only, never variable values. Existing templates with variable
name-to-value mappings must be migrated to lists and their values moved to the
dotenv file. The same name in multiple scopes uses the same dotenv value.
