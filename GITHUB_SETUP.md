# Publish Twiggy Genie to GitHub

I cannot create a repository inside your personal GitHub account without your account authorization. Use these steps to publish this prepared source.

1. Sign in at https://github.com/new.
2. Repository name: `twiggy-genie`.
3. Select **Public**. Do not initialize with a README, license or `.gitignore` because these are already included.
4. Open a terminal inside the extracted `twiggy-genie` folder and run:

```bash
git init
git add .
git commit -m "Build Twiggy Genie AI food ordering platform"
git branch -M main
git remote add origin https://github.com/YOUR-USERNAME/twiggy-genie.git
git push -u origin main
```

Replace `YOUR-USERNAME` with your GitHub username. GitHub may ask you to authenticate using the browser or Git Credential Manager. Never paste a password or access token into this project or share it in chat.

## Deploy

After the push, open https://dashboard.render.com/ and choose **New → Blueprint**. Connect the public `twiggy-genie` repository and deploy the `render.yaml` blueprint. Set/verify `APP_SECRET` as a generated secret. After deployment, check:

- `https://YOUR-SERVICE.onrender.com/` — website
- `https://YOUR-SERVICE.onrender.com/health` — health check
- `https://YOUR-SERVICE.onrender.com/docs` — API documentation
- `https://YOUR-SERVICE.onrender.com/mcp` — MCP endpoint (requires MCP SDK dependency and bearer token)

A Render free instance may sleep and SQLite may not persist without a persistent disk. The competition asks the live link to remain available through January 31, so choose hosting/storage that actually satisfies that requirement. Verify the MCP endpoint using MCP Inspector after deployment; do not submit until that check passes.
