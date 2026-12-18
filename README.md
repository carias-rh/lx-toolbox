# LX Toolbox

Automation tools for various work tasks including lab operations, ServiceNow, and Jira. 

## Features
- **ServiceNow to Jira AI Processor**: LLM-powered ticket classification, analysis, and Jira ticket preparation — [Models.corp](https://models.corp.redhat.com/portal/) (Red Hat VPN) is the team default; local Ollama is a fallback
- **QA Automation**: Run automated QA tests on lab exercises
- **Lab Operations**: Create, start, stop, delete, and manage labs
- **User Impersonation**: Switch to different users for testing
- **Multi-Platform Support**: ROL, Factory, and China (`--env` flag)
- **ServiceNow Auto-Assignment**: Automated ticket assignment with team-specific configurations
- **Link Checker**: Validate external links in course content with PDF/JSON reports and Jira integration

## Prerequisites

- Fedora CSB (Corporate Standard Build) laptop with sudo for RPM packages
- Red Hat VPN (required for Models.corp and `snow-ai`)
- Firefox or Chrome
- Python 3.8+ (installed by the playbook if needed)

## Installation

Install on your laptop, not on a Lab Workstation. Tested on Fedora 42 CSB.

```bash
git clone https://github.com/carias-rh/lx-toolbox.git
cd lx-toolbox
./install.sh
```

`./install.sh` runs Ansible (packages, venv, geckodriver + wrappers in `/usr/bin`, `LX_TOOLBOX_DIR` in `/etc/environment`) then a wizard that:

1. Checks the Red Hat VPN can reach [Models.corp](https://models.corp.redhat.com/portal/)
2. Writes `RH_USERNAME`, `SIGNATURE_NAME`, Models.corp `USER_KEY`, and Jira REST credentials (`JIRA_EMAIL` + API token)
3. Copies `config/config.ini` with ROL, Factory, and China Platform URLs and the assigned-to-me Feedback Queue

Re-run `./install.sh` (or `scripts/setup-wizard.sh` alone) to rotate keys; Enter keeps existing values.

Machine-only (no wizard): `ansible-playbook playbooks/setup.yml --ask-become-pass`

Optional local Ollama: `ansible-playbook playbooks/setup.yml --ask-become-pass -e install_ollama=true`

## Usage

After install, wrappers are in `/usr/bin` so they work from a terminal, systemd user timers, and Selenium (`geckodriver` is on the same PATH). `~/.local/bin` is **not** used: Fedora CSB systemd user sessions do not include it.

Docs say **Platform**; the CLI flag stays `--env` (`rol`, `factory`, `china`).

### Quick Start (Wrapper Commands)

Lab wrappers default to ROL. `qa` and `qa-report` default to Factory.

```bash
# Start a lab
start rh124-9.3
start do180 factory          # Factory Platform

# Stop a lab
stop rh124-9.3
stop do180 factory

# Delete a lab
delete rh124-9.3
delete do180 factory

# Recreate a lab (delete + create)
recreate rh124-9.3
recreate do180 factory

# Impersonate a user
impersonate rh124-9.3 jsmith
impersonate do180-4.14 jsmith

# Run QA automation (Factory by default)
qa 124 2.3                        # Chapter 2.3 on Factory
qa do180 ch02s05 rol              # Rare: QA on ROL

# Check links (experimental; installed, not covered by the wizard)
check-links --course do280-4.18
check-links --course rh124 --all-versions
check-links --course do180 --create-jira
check-links                         # Check all courses

# Process SNOW tickets with AI
snow-ai                             # Process tickets from user queue
snow-ai --ticket INC12345678        # Process specific ticket
snow-ai -t INC111 -t INC222         # Process multiple tickets
```

All wrapper commands support `-h` or `--help` for usage information.

### Full lx-tool Commands

For advanced usage or when wrapper commands aren't available, use `lx-tool` directly:

```bash
# Lab operations
lx-tool lab start rh124-9.3 --env rol --browser firefox
lx-tool lab stop rh124-9.3
lx-tool lab create rh124-9.3
lx-tool lab delete rh124-9.3
lx-tool lab recreate rh124-9.3
lx-tool lab impersonate rh124-9.3 student01
```
## ServiceNow to Jira AI Processor

The ServiceNow to Jira AI Processor uses an LLM to analyze and classify ServiceNow Feedback tickets, automatically preparing Jira tickets for content or environment issues. It supports two providers: **Models.corp** (Red Hat internal cloud, recommended) and a **local Ollama** instance.

### Prerequisites

**Option A — Models.corp (team default, Red Hat VPN required)**

Portal: [models.corp.redhat.com/portal](https://models.corp.redhat.com/portal/).
Docs: [Models.corp MaaS](https://gitlab.cee.redhat.com/models-corp/user-documentation/-/tree/main/maas).

**Option B — Local Ollama**

- Install Ollama from [ollama.ai](https://ollama.ai)
- Pull a model: `ollama pull ministral-3:8b`

### Configuration

Add one of the following blocks to your `.env` file:

```bash
# ── Option A: Models.corp MaaS ─────────────────────────────────────────────
# Portal: https://models.corp.redhat.com/portal/  (MAAS_API_KEY → USER_KEY)
# Not developer.models.corp.redhat.com/admin/applications
LLM_PROVIDER=openai
OPENAI_MODEL=granite-4-1-8b
OPENAI_BASE_URL=https://models.corp.redhat.com/oai/v1
USER_KEY=<your-maas-api-key>
OPENAI_TIMEOUT_SECONDS=600
OPENAI_MAX_TOKENS=4096

# ── Option B: Local Ollama ───────────────────────────────────────────────────
# LLM_PROVIDER=ollama
# OLLAMA_MODEL=ministral-3:8b
# OLLAMA_HOST=http://127.0.0.1:11434
# OLLAMA_TIMEOUT_SECONDS=600
# OLLAMA_MAX_NUM_CTX=32768

# Your signature for responses
SIGNATURE_NAME=Your Name
```
`config/config.ini` (copied from the example by the wizard) uses `https://hub.redhat.com` and the assigned-to-me Feedback Queue — whoever is signed into ServiceNow.

Jira REST (`JIRA_URL`, `JIRA_EMAIL`, `JIRA_API_TOKEN`) is required so Affects versions can be fetched from PTL. Create a token at [Atlassian API tokens](https://id.atlassian.com/manage-profile/security/api-tokens). Email is your Atlassian login (usually SSO). If REST is down, the create-dialog dropdown is still used.
### CLI Commands

```bash
# Process all tickets in your feedback queue (wrapper command)
snow-ai

# Process specific tickets
snow-ai -t RITM0123456 -t RITM0123457

# Use Chrome instead of Firefox
snow-ai --browser chrome

# Run in a specific environment
snow-ai --env factory
```

Opens a separate browser window per ticket with organized tabs for efficient processing.

### How It Works

The SNOW AI Processor follows this workflow for each ticket:

1. **Ticket Retrieval**: Fetches ticket details from ServiceNow (description, course, chapter, section, URL)

2. **Classification**: Uses the LLM to classify the ticket as:
   - **Content Issue**: Typos, incorrect instructions, missing steps, outdated content
   - **Environment Issue**: Lab script failures, stuck labs, platform limitations
   - **Manual Review**: UI suggestions, complaints, complex issues

3. **Language Detection & Translation**: Detects non-English feedback and translates it

4. **Guide Text Extraction**: Navigates to the course section in ROL and extracts the relevant content

5. **Analysis**: Uses the LLM to:
   - Compare student feedback with the guide text
   - Determine if the issue is valid
   - Suggest corrections
   - Generate a Jira-ready title

6. **Response Generation**: Crafts a professional response to the student

7. **Jira Preparation**: Opens a prefilled Jira ticket with:
   - Course and section information
   - Translated issue description
   - Suggested workaround
   - Component and version pre-selected

### Browser Window Layout

Each ticket gets its own browser window with 4 tabs:

| Tab | Content |
|-----|---------|
| **Tab 1** | ServiceNow ticket (zoomed for readability) |
| **Tab 2** | ROL course section (guide content) |
| **Tab 3** | Jira search (find similar existing tickets) |
| **Tab 4** | Jira create (prefilled new ticket form) |

This layout enables quick context switching and manual review before submitting tickets.

### Supported Issue Types

**Content Issues** (automatically creates Jira):
- Typos or grammatical errors
- Incorrect or outdated instructions
- Missing steps or commands
- Mismatches between video and guide
- Incomplete exercise information

**Environment Issues** (suggests debugging steps):
- Lab start/finish script failures
- Labs stuck in starting/stopping state
- Platform-specific limitations (e.g., vim visual mode)
- OpenShift lab first-boot delays

**Video Issues** (creates Jira if videos exist, otherwise informs student):
- Video not available or cannot be found
- Video doesn't match section/chapter content
- Video subtitles incorrect, missing, or translation issues
- Video technical problems (bad cuts, audio sync)
- Video player not working
- Exercise/guide mismatch with instructor video




## QA Reports

The QA automation generates reports incrementally as you work through exercises. Reports are saved to `qa_reports/<environment>/<course_id>/` and include:

- **`qa_data.json`**: Source of truth, loaded automatically on subsequent runs
- **`qa_report_<course>.adoc`**: AsciiDoc report with a Summary jump table (links to each Section), PASS/FAIL row tint, per-exercise timings, boxed screenshots, and any Defects filed during the run
- **`qa_results_<course>.csv`**: CSV matching the Google Sheets tracking format, plus a Defects column
- **`screenshots/`**: Console screenshots for each `lab start` / mid-exercise / `lab grade` / `lab finish`

During a QA Run the prompt asks for Defect URLs (Jira URL or `PTL-12345`, empty if none) **before** PASS/FAIL. A Defect does not change the QA Result.

Reports persist across runs. If you stop midway and resume later, previous results are preserved. Re-running an exercise overwrites its old data.

### Converting Reports

Use the `qa-report` wrapper to convert the AsciiDoc report for sharing:

```bash
# Convert to DOCX (upload to Google Drive → open as Google Doc).
# PASS/FAIL cells are tinted after conversion so colours survive the import.
qa-report do280-4.14                   # defaults to factory environment

# Specify environment
qa-report do280-4.14 rol

# Convert to HTML (viewable in any browser)
qa-report do280-4.14 factory html

# Convert to PDF
qa-report do280-4.14 factory pdf
```

**Requirements for conversion:**
- `asciidoctor` — `sudo dnf install rubygem-asciidoctor`
- `pandoc` — `sudo dnf install pandoc` (for DOCX output)
- `asciidoctor-pdf` — `sudo dnf install rubygem-asciidoctor-pdf` (for PDF output)

### Report Directory Structure

```
qa_reports/
├── factory/
│   └── do280-4.14/
│       ├── qa_data.json
│       ├── qa_report_do280-4.14.adoc
│       ├── qa_results_do280-4.14.csv
│       └── screenshots/
│           ├── ch01s02_start.png
│           ├── ch01s02_grade.png
│           ├── ch01s02_finish.png
│           └── ...
├── rol/
│   └── rh124-9.3/
│       └── ...
└── china/
    └── ...
```

## Link Checker Commands

The Link Checker functionality validates all external links in course content (References sections) and generates comprehensive reports.

**Basic Usage:**

```bash
# Check links in a specific course
check-links --course do280-4.18

# Check all available versions of a course
check-links --course rh124-9.3 --all-versions

# Check all courses in the catalog
check-links
```

**Key Features:**

- **Automatic link validation**: Checks all external links in course References sections
- **Screenshot capture**: Takes screenshots of each visited link (including error pages)
- **Comprehensive reports**: Generates both PDF and JSON reports
- **Retry mechanism**: Automatically retries failed links before final report
- **Multi-version support**: Can check all versions of a course
- **Anti-crawler workaround**: Will overcome website limitations for bots
- **Jira integration**: Optionally creates prefilled Jira tickets for broken links
- **Fast validation**: Uses containerized `linkchecker` tool for quick checks when screenshots aren't needed
- **Authenticated access**: Automatically logs into access.redhat.com to check knowledge base articles that require authentication (avoiding 403 Forbidden errors)

**Report Structure:**

- **PDF Report**: Includes course summary, broken links with hyperlinks, embedded screenshots, and detailed section-by-section breakdown
- **JSON Report**: Machine-readable format for alternative validation methods
- **Screenshots**: Organized by run timestamp, course name, version, and section name

**Command Options:**

- `--course, -c`: Specific course ID to check (e.g., `rh124-9.3`). Checks all courses if omitted
- `--env, -e`: Environment (rol, factory, china). Default: rol
- `--browser, -b`: Browser to use (firefox, chrome). Default: firefox
- `--headless/--no-headless`: Run browser in headless mode. Default: no-headless
- `--output-dir, -d`: Directory to save reports. Default: current directory
- `--screenshots/--no-screenshots`: Take screenshots of visited links. Default: screenshots enabled
- `--screenshots-dir, -s`: Directory to save screenshots. Default: `./link_checker_screenshots`
- `--retry/--no-retry`: Retry failed links before generating report. Default: retry enabled
- `--all-versions/--single-version`: Check all available versions of the course. Default: single version
- `--create-jira/--no-jira`: Create prefilled Jira tickets for broken links. Default: disabled

**Examples:**

```bash
# Quick check without screenshots (faster)
check-links --course do280-4.18 --no-screenshots

# Check all versions with custom output directory
check-links --course rh124-9.3 --all-versions --output-dir ./reports

# Check all courses and create Jira tickets for broken links
check-links --create-jira

# Custom screenshots directory
check-links --course do280-4.18 --screenshots-dir ./my_screenshots

# Skip retry for faster execution
check-links --course do280-4.18 --no-retry

# Headless mode for automated runs
check-links --course do280-4.18 --headless
```

**How It Works:**

1. **Navigation**: Logs into ROL and navigates to the course(s)
2. **Section Discovery**: Expands the table of contents and collects all sections (excluding summaries, labs, quizzes, etc.)
3. **Link Extraction**: Extracts all external links from References sections
4. **Link Validation**: 
   - Uses containerized `linkchecker` for fast validation (when screenshots disabled)
   - Uses Selenium for validation with screenshots
   - Supports parallel checking for faster execution
5. **Retry Round**: Optionally retries failed links to catch transient errors
6. **Report Generation**: Creates PDF (with screenshots) and JSON reports
7. **Jira Integration**: Optionally creates prefilled Jira tickets with broken links, hyperlinks to course sections, and attached reports

**Screenshot Organization:**

Screenshots are organized in a hierarchical structure:
```
link_checker_screenshots/
└── 20251228_143022/          # Run timestamp
    └── do280/                 # Course name
        └── 4.18/             # Version
            └── Section_1.2/  # Section name
                └── screenshot_*.png
```

**Jira Ticket Features:**

When `--create-jira` is enabled, the tool creates prefilled Jira tickets with:
- Course information and version
- Table of broken links with clickable section hyperlinks
- Links to search for existing tickets (prevents duplicates)
- Attached PDF and JSON reports
- Opens in a new window to avoid interfering with link checking

**Excluded Sections:**

The following section types are automatically excluded from checking:
- Sections containing "summary" in the title
- Sections containing "lab:", "guided exercise:", "quiz:" in the title
- "Comprehensive Review" sections
- "Preface" sections

### Command Options

- `--env, -e` : Specify environment (rol, factory, china)
- `--browser, -b` : Choose browser (firefox, chrome)
- `--headless` : Run in headless mode
- `--no-headless` : Run with browser visible


## Configuration

See [CREDENTIALS.md](CREDENTIALS.md) for detailed information on setting up credentials.

### Authentication and Login

The automation assists with login by autofilling credentials when configured:
- **Username** is autofilled when `RH_USERNAME` is set

### Quick Setup

1. Create a `.env` file with your credentials:
   ```
   RH_USERNAME=your_username
   SNOW_INSTANCE_URL=
   SNOW_API_USER=your_snow_user
   SNOW_API_PASSWORD=your_snow_password
   ```

2. Test your configuration:
   ```bash
   lx-tool config
   lx-tool snow test
   ```



## ServiceNow Auto-Assignment

The ServiceNow auto-assignment feature supports multiple teams with different configurations:

### Team Configurations

- **T1 Team (`t1`)**: RHT Learner Experience
  - Handles standard support requests
  - Supports round-robin assignment
  - Automatic acknowledgment messages
  - Handles special cases (iqlaserpress.net emails)

- **T2 Team (`t2`)**: RHT Learner Experience - T2  
  - Handles feedback tickets
  - Automatic user name lookup via LMS API
  - Auto-resolution for specific reporters
  - Course information extraction

### Adding New Teams

To add a new team, modify the `_load_team_configurations()` method in `lx_toolbox/core/servicenow_handler.py`:

```python
teams["new_team"] = TeamConfig(
    team_name="Your Team Name",
    assignment_group_id="your_group_sys_id", 
    category="Your Category",
    acknowledgment_template="Your template with {customer_name} and {assignee_name}",
    # ... other configuration options
)
```

### ServiceNow Auto-Assignment Commands

```bash
# Test ServiceNow and LMS connections
lx-tool snow test

# List unassigned tickets for a team
lx-tool snow list-tickets t1
lx-tool snow list-tickets t2 --limit 20

# Run single auto-assignment cycle
lx-tool snow assign t1
lx-tool snow assign t2 --assignee "John Doe"

# Run continuous auto-assignment
lx-tool snow assign t1 --continuous
lx-tool snow assign t2 --continuous --interval 120
```
## Project Structure

```
lx-toolbox/
├── lx_toolbox/          # Main Python package
│   ├── core/            # Core business logic
│   │   ├── base_selenium_driver.py
│   │   ├── jira_handler.py
│   │   ├── lab_manager.py
│   │   ├── qa_report.py
│   │   ├── servicenow_autoassign.py
│   │   ├── servicenow_handler.py
│   │   └── snow_ai_processor.py
│   ├── utils/           # Utility modules
│   │   ├── config_manager.py
│   │   ├── course_resolver.py
│   │   ├── helpers.py
│   │   └── keyboard_handler.py
│   └── main.py          # CLI entry point
├── config/              # Configuration files
│   └── config.ini
├── scripts/             # Wrapper scripts
│   └── lx-tool
├── playbooks/           # Ansible machine install
├── install.sh           # Team entry: playbook + credential wizard
├── .env                 # Environment variables (credentials)
└──  requirements.txt     # Python dependencies
```

## Troubleshooting

If you encounter "Username not configured":
1. Ensure `.env` file exists in the project root
2. Check variable names are correct (case-sensitive)
3. Verify no spaces around `=` in `.env` file
4. Run `lx-tool config` to check configuration


For SNOW AI Processor issues:

**Models.corp provider (`LLM_PROVIDER=openai`)**
1. Connect to the Red Hat VPN. `USER_KEY` is the MaaS API key from [models.corp.redhat.com/portal](https://models.corp.redhat.com/portal/) ([MaaS docs](https://gitlab.cee.redhat.com/models-corp/user-documentation/-/tree/main/maas)). HTTP 403 against an `apicast` URL means the old 3scale gateway — set `OPENAI_BASE_URL=https://models.corp.redhat.com/oai/v1` and `OPENAI_MODEL=granite-4-1-8b`.
2. Do not set `OPENAI_API_KEY` in `.env`; use `USER_KEY` instead to avoid collision with a real OpenAI key that may be set in your shell environment
3. Do not use keys from `developer.models.corp.redhat.com/admin/applications` (Apicast application keys)

**Local Ollama provider (`LLM_PROVIDER=ollama`)**
1. Verify Ollama is running: `ollama list`
2. Test the model directly: `ollama run ministral-3:8b "Hello"`
3. Check `OLLAMA_HOST` in `.env` points to a reachable Ollama server (default `http://127.0.0.1:11434`)
4. Ensure the model specified in `OLLAMA_MODEL` is downloaded
5. For slow responses, consider a smaller model (e.g., `qwen3:8b`)
6. If LLM JSON parsing fails on a bare `{` response, the prompt likely exceeded Ollama's context window and got truncated; raise `OLLAMA_MAX_NUM_CTX` in `.env` (the app already auto-sizes `num_ctx` per request based on prompt length, up to this cap)

For ServiceNow issues:
1. Test connections with `lx-tool snow test`
2. Verify ServiceNow credentials and permissions
3. Check that assignment group IDs are correct

## Contributing

1. Create a feature branch
2. Make your changes
3. Add tests if applicable
4. Submit a pull request


