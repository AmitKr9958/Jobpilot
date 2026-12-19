# GitHub Access Setup for Claude Code

This document provides instructions for future Claude Code sessions to access the JobPilot Pro repository.

## Repository Details

- **Repository URL:** https://github.com/AmitKr9958/Jobpilot.git
- **Owner:** AmitKr9958
- **Default Branch:** main
- **Current Branch:** feature/links-and-mcp

## Authentication Setup

### Option 1: GitHub CLI (Recommended)

The GitHub CLI (`gh`) is the preferred authentication method. It's installed at:
```
/c/Program Files/GitHub CLI/gh
```

#### Verify Authentication
```bash
gh auth status
```

#### Re-authenticate (if needed)
```bash
gh auth login
# Select: GitHub.com -> Web browser -> HTTPS -> Git credential helper
```

### Option 2: Git Credential Helper

Git is configured to use the credential manager:
```bash
git config --global credential.helper
# Output: manager-core
```

#### Manual Credential Setup (if needed)
```bash
git config --global credential.helper store
# Then push/fetch will prompt for credentials
```

## Repository Access Verification

### Check Repository Access
```bash
gh repo view AmitKr9958/Jobpilot
```

### Fetch Remote Changes
```bash
git fetch origin
```

### Check Branch Status
```bash
git branch -a
git log --oneline origin/main -3
```

## Working with the Repository

### Standard Workflow

1. **Fetch latest changes:**
   ```bash
   git fetch origin
   ```

2. **Create a feature branch:**
   ```bash
   git checkout -b feature/your-feature-name
   ```

3. **Make changes and commit:**
   ```bash
   git add <files>
   git commit -m "your commit message

   Co-Authored-By: Claude Opus 4.5 <noreply@anthropic.com>"
   ```

4. **Push to remote:**
   ```bash
   git push -u origin feature/your-feature-name
   ```

5. **Create Pull Request:**
   ```bash
   gh pr create --title "Your PR title" --body "Your PR description"
   ```

### Security Checklist Before Push

- [ ] No `.env` files or environment files staged
- [ ] No SECRET_KEY, passwords, or API keys in changes
- [ ] `.env` pattern in `.gitignore` is working:
  ```bash
  git status --porcelain | grep -E "^\.env|\.env\." || echo "No .env files would be committed"
  ```

### Common Commands

| Command | Purpose |
|---------|---------|
| `git status` | Check working tree status |
| `git diff` | View unstaged changes |
| `git diff --cached` | View staged changes |
| `git pull` | Fetch and merge from origin |
| `git push` | Push current branch to origin |

## Troubleshooting

### Authentication Errors
If you see "remote: Permission to AmitKr9958/Jobpilot.git denied":
1. Run `gh auth status` to check login
2. If not logged in, run `gh auth login`
3. Verify you're using the correct GitHub account

### Non-Fast-Forward Errors
If push is rejected:
1. Run `git fetch origin`
2. Check if someone else pushed changes
3. Consider creating a PR instead of direct push

### CLI Not Found
If `gh` command is not found:
```bash
# Add to PATH (adjust path as needed for your setup)
export PATH="/c/Program Files/GitHub CLI:$PATH"
```

## Recent Commits

For reference, the last known commits on each branch:

- **main:** Latest production-ready state
- **feature/links-and-mcp:** Current working branch with documentation updates

---
*Last updated: 2026-12-19*