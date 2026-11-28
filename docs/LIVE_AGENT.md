# Live AI agent setup and verification

Offline simulation remains the default and works without credentials. Live AI agent mode sends the topic to a backend-configured, tool-capable OpenAI Chat Completions provider. That provider selects read-only public GitHub repository search and details calls. The official AG-UI LangGraph adapter streams the graph's lifecycle, state, tool and text events to HttpAgent.

## Install and start

Use Python 3.10+ and Node.js 20.19+ or 22.12+ with npm. Run from the agui-live-lab project directory.

For a hosted OpenAI-compatible provider, use PowerShell:

    $env:AGENTPULSE_LLM_BASE_URL = 'https://api.openai.com/v1'
    $env:AGENTPULSE_LLM_MODEL = Read-Host 'Tool-capable model ID from your provider'
    $key = Read-Host 'Provider API key' -AsSecureString
    $env:AGENTPULSE_LLM_API_KEY = [System.Net.NetworkCredential]::new('', $key).Password
    Remove-Variable key
    py -3.10 launch.py

Use your provider's API base URL in place of the OpenAI example when applicable. The URL should end at the API base (usually /v1). The client adds /chat/completions. Use the installed Python version if it differs from the launcher example.

On macOS or Linux with Bash:

    export AGENTPULSE_LLM_BASE_URL='https://api.openai.com/v1'
    read -rp 'Tool-capable model ID: ' AGENTPULSE_LLM_MODEL
    read -rsp 'Provider API key: ' AGENTPULSE_LLM_API_KEY; printf '\n'
    export AGENTPULSE_LLM_MODEL AGENTPULSE_LLM_API_KEY
    python3 launch.py

For an already running local Ollama server, choose a tool-capable installed model from ollama list. In the shell launching the backend, set the provider URL and model. For example, in PowerShell:

    ollama list
    $env:AGENTPULSE_LLM_BASE_URL = 'http://127.0.0.1:11434/v1'
    $env:AGENTPULSE_LLM_MODEL = Read-Host 'Installed tool-capable Ollama model tag'
    Remove-Item Env:AGENTPULSE_LLM_API_KEY -ErrorAction SilentlyContinue
    py -3.10 launch.py

A compatible local server must support streaming Chat Completions and tool schemas. Use its loopback API base URL and installed model name. A key is optional on loopback. The backend requires HTTPS for other addresses. The initial launcher installs both dependency sets. After installation, add --skip-install on later runs. Restart the launcher after changing the environment.

GitHub authentication is optional for public data. Set GITHUB_TOKEN in the same backend environment if unauthenticated rate limits are insufficient. Use a least-privilege token. Keep all credentials out of Vite environment variables and source files.

## Run a comparison

1. Open http://127.0.0.1:5173 and select **Live AI agent**.
2. Enter **Compare fastapi/fastapi and pallets/flask using public GitHub repository metadata and cite both repositories.**
3. Click **Run research workflow**. Inspect the model-selected calls and returned metadata under Tool calls, state under State updates, and the terminal event under Lifecycle.
4. Export the trace or open the Experiment log. Both identify the mode. Browser history entries last until the page reloads.

The tools issue GET requests to GitHub's API and return selected public metadata. README retrieval is intentionally omitted, so repository README text never enters the model context. Public metadata also remains untrusted. The graph requires usable tool results and GitHub citations from those results before it marks a run finished. A provider can still make mistakes in its interpretation of the metadata. GitHub tool failures report safe messages. Provider timeouts, rate limits, and other failures surface as RUN_ERROR. Live mode never falls back to offline example data.

## Test commands

    .venv\Scripts\python.exe -m pip check
    .venv\Scripts\python.exe -m pytest backend/tests -v -s
    cd frontend
    npm run build
    npx playwright install chromium
    npm run test:e2e

On macOS or Linux, use .venv/bin/python. Start both app services before running the browser suite. Set AGENTPULSE_CHROMIUM_PATH if using installed Chrome rather than Playwright Chromium.

## References

- [Official AG-UI LangGraph adapter](https://github.com/ag-ui-protocol/ag-ui/tree/main/integrations/langgraph/python)
- [ChatOpenAI configuration](https://reference.langchain.com/python/langchain-openai/chat_models/base/ChatOpenAI)
- [GitHub REST API rate limits](https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api)
- [Ollama OpenAI-compatible API](https://docs.ollama.com/api/openai-compatibility)

## Live evidence

See the [live verification report](LIVE_LLM_TEST_REPORT.md) for recorded runs using local Ollama and real public GitHub metadata. Automated tests use provider fixtures.

## Restart the portable Windows setup used for this verification

The standalone runtime and model cache are under .local-agent, which is ignored by Git. These commands use the runtime already installed there. For a new Windows checkout, obtain the official standalone archive through the [Ollama Windows documentation](https://docs.ollama.com/windows) and extract it into .local-agent first.

In a PowerShell terminal from the project directory, start Ollama:

    $env:OLLAMA_MODELS = Join-Path (Get-Location).Path '.local-agent/models'
    $env:OLLAMA_CONTEXT_LENGTH = '4096'
    $env:OLLAMA_NUM_PARALLEL = '1'
    .\.local-agent\ollama.exe serve

In a second PowerShell terminal, download the model if it is missing, then launch AgentPulse:

    .\.local-agent\ollama.exe pull qwen3:4b-instruct
    $env:AGENTPULSE_LLM_BASE_URL = 'http://127.0.0.1:11434/v1'
    $env:AGENTPULSE_LLM_MODEL = 'qwen3:4b-instruct'
    Remove-Item Env:AGENTPULSE_LLM_REASONING_EFFORT -ErrorAction SilentlyContinue
    py -3.10 launch.py --skip-install

For a first-time dependency install, omit --skip-install. Use Live AI agent in the dashboard. The reasoning effort setting is optional and applies only to providers that support it. The local model needs no provider API key.
