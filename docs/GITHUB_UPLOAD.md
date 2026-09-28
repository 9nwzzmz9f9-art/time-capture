# Uploading This Repository to GitHub

## Recommended: private repository

Because this application is associated with a work workflow, use a private repository unless you have explicit approval to publish the source more broadly.

The repository's `.gitignore` prevents common Time Capture runtime data from being committed, but always review `git status` before pushing.

## Option A - Git command line

### Create the GitHub repository

On GitHub:

1. Create a new repository, for example `time-capture`.
2. Choose **Private** visibility.
3. Do **not** initialize it with a README, `.gitignore`, or license because those files already exist locally.
4. Create the repository and copy its HTTPS URL.

### Initialize and push this folder

Open Command Prompt or PowerShell in the folder containing this README and run:

```bat
git init
git add .
git status
git commit -m "Initial import of Time Capture v1.5.1"
git branch -M main
git remote add origin https://github.com/YOUR-USER/YOUR-REPO.git
git push -u origin main
```

Review the `git status` output before the commit. Runtime files such as `ProjectList.xlsx`, `Database`, `Exports`, `Logs`, and `Config/settings.json` should not appear as staged files.

Optionally tag the current version:

```bat
git tag -a v1.5.1 -m "Time Capture v1.5.1"
git push origin v1.5.1
```

## Option B - GitHub web upload

If Git is not installed or company restrictions make command-line authentication difficult:

1. Create a new **Private** repository on GitHub.
2. Do not initialize it with a README, `.gitignore`, or license.
3. On the empty repository page, choose the option to upload existing files.
4. Drag the **contents** of this repository folder into the upload area, preserving folders.
5. Use a commit message such as `Initial import of Time Capture v1.5.1`.
6. Commit to `main`.

The command-line approach is better for ongoing development because future updates become simple commits and pushes rather than repeated browser uploads.

## Future updates

After editing the local repository:

```bat
git status
git add .
git status
git commit -m "Describe the change"
git push
```

Always inspect the second `git status` before committing.
