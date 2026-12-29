"""Where each list comes from: steps a person can follow, a request they can send to IT, and a sample file.

Written for someone who has never exported anything. The steps for a named product describe its usual menus.
They were not checked against a live product in this build, which connects to nothing, and menus move: every
guide says so and offers a request to send to whoever looks after that system instead. Nothing here is sent by
DeputyGuard: a request is text for a person to copy.
"""
from __future__ import annotations

UNCHECKED = ("These steps describe the product's usual menus. They were not checked against the live product in "
             "this build, and menus move. If a step does not match what you see, send the request below instead.")

GUIDES: tuple[dict, ...] = (
    {
        "format": "roster", "name": "Staff list", "who": "Whoever runs payroll, HR or your sign-in directory.",
        "needs": "One line for each person with their name. A staff number or work email is used if the file has "
                 "one. If it has neither, each person is identified by their name as written, and two people with "
                 "exactly the same name are left out until you add something that tells them apart.",
        "products": [
            {"product": "Microsoft 365 admin centre", "steps": [
                "Sign in to the admin centre as an administrator.",
                "Open Users, then Active users.",
                "Choose Export users. A CSV file is downloaded.",
                "Drop that file here. Display name, User principal name and Department are read; the rest is ignored."]},
            {"product": "Google Workspace admin console", "steps": [
                "Sign in to the admin console as an administrator.",
                "Open Directory, then Users.",
                "Choose Download users and pick CSV.",
                "This export keeps first and last name apart. Add one column called Name holding both, then drop "
                "the file here."]},
            {"product": "A payroll or HR system", "steps": [
                "Open the list of employees.", "Look for Export, Download or Reports and choose CSV.",
                "Include name, department and, for anyone leaving, their last day."]},
        ],
        "ask": "Hello,\n\nCould you send me a CSV export of our current staff? One line for each person, with their "
               "full name, department and, if anyone is leaving, their last day. A staff number or work email is "
               "useful if the export has one, but not needed.\n\nIt is for our list of who answers for each AI "
               "tool and automation. The file stays on my computer.\n\nThank you",
        "sample": "Name,Department,Last day\nAna Ruiz,Finance,\nBo Lind,Finance,2026-11-30\nCy Okoro,Studio,\n",
    },
    {
        "format": "device_software", "name": "Computers and their software",
        "who": "Whoever manages your computers: an IT person, or the IT provider you pay.",
        "needs": "One line for each application on each computer. A computer's code is enough, and if the file "
                 "also has the computer's name or its main user, those are shown beside the code so that you never "
                 "choose from codes alone.",
        "products": [
            {"product": "A device management or remote support tool", "steps": [
                "Open its Reports section.",
                "Choose the software inventory report, sometimes called installed applications.",
                "Include the computer name and, if offered, the primary or signed-in user.",
                "Export as CSV and drop the file here."]},
        ],
        "ask": "Hello,\n\nCould you send me a CSV of the software installed on each of our computers? One line "
               "for each application on each computer, with the computer's name or tag, the application name and, "
               "if your tool has them, the publisher, the version, the department and the main user of the "
               "computer.\n\nIt is to find which AI apps are installed and where. The file stays on my computer.\n\n"
               "Thank you",
        "sample": "Device ID,Computer name,Primary user,Application,Publisher,Version,Department,Status\n"
                  "D-001,Front desk laptop,Ana Ruiz,ChatGPT,OpenAI,1.2026.330,Studio,reporting\n"
                  "D-001,Front desk laptop,Ana Ruiz,Microsoft Excel,Microsoft,16.92,Studio,reporting\n"
                  "D-002,Drawing workstation,Cy Okoro,Perplexity,Perplexity AI,2.41.0,Studio,reporting\n",
    },
    {
        "format": "aggregate_apps", "name": "Application summary",
        "who": "Whoever manages your computers or your software licences.",
        "needs": "One line for each application with how many computers it is on. It names no computer and no "
                 "person, and it is kept on every plan without counting as your one computer list.",
        "products": [
            {"product": "Microsoft Intune admin centre", "steps": [
                "Sign in to the Intune admin centre.", "Open Apps, then Monitor, then Discovered apps.",
                "Choose Export. A CSV file is downloaded.", "Drop that file here."]},
            {"product": "A software or licence dashboard", "steps": [
                "Open the list of applications.", "Make sure it shows how many computers each is installed on.",
                "Export it as CSV and drop the file here."]},
        ],
        "ask": "Hello,\n\nCould you send me a CSV listing the applications installed across our computers, with "
               "how many computers each one is on? Application name, publisher and device count are enough. It "
               "does not need to name any computer or person.\n\nIt is to see which AI apps we use. The file "
               "stays on my computer.\n\nThank you",
        "sample": "Application name,Publisher,Device count,Report date\nChatGPT,OpenAI,17,2026-12-22\n"
                  "Microsoft 365 Copilot,Microsoft,31,2026-12-22\nOtter.ai,Otter.ai Inc.,4,2026-12-22\n",
    },
    {
        "format": "asset_register", "name": "Automations and agents you know about",
        "who": "You, and anyone who built a script, a flow or a bot for the business.",
        "needs": "One line for each automation, agent or AI tool with its name. No key and no staff number is "
                 "needed: a line with only a name is kept under that name. You can also add one by typing, on "
                 "the Inventory page.",
        "products": [
            {"product": "A spreadsheet", "steps": [
                "Download the sample file below and open it in your spreadsheet program.",
                "Replace its lines with yours: a name, what it is for and who answers for it.",
                "Save it as CSV and drop the file here."]},
        ],
        "ask": "Hello,\n\nI am making a list of the automations, scheduled scripts, flows, bots and AI agents the "
               "business relies on. Could you reply with the ones you built or look after? For each: its name, "
               "what it does in a sentence, and who should answer for it.\n\nThank you",
        "sample": "Name,Type,Owner,Purpose,Status\nInvoice matcher,automation,Ana Ruiz,Matches invoices to orders,active\n"
                  "Meeting notes assistant,agent,Cy Okoro,Summarises client meetings,active\n",
    },
    {
        "format": "access_grants", "name": "Access list",
        "who": "Whoever administers your file storage, mailboxes or sign-in directory.",
        "needs": "One line for each thing an automation is allowed to do: the automation's key, what it can reach "
                 "and whether it can read, change, delete or send. The key must be the one your automation list "
                 "uses, because nothing else ties a permission to an automation.",
        "products": [
            {"product": "The system that grants the access", "steps": [
                "Open its permissions or app access report.",
                "Filter to service accounts, apps or connectors, not people.",
                "Export as CSV. Add a column with the key of the automation each line belongs to.",
                "Drop the file here."]},
        ],
        "ask": "Hello,\n\nCould you send me a CSV of what our automations and service accounts are permitted to "
               "reach? One line for each permission: which automation or service account, which folder, mailbox "
               "or system, and whether it can read, change, delete or send.\n\nIt is to see what would be affected "
               "if one were switched off. The file stays on my computer.\n\nThank you",
        "sample": "Asset key,Resource,Operation,Resource name,Resource type,Classification\n"
                  "name-invoice-matcher,share-invoices,read,Invoices folder,store,confidential\n"
                  "name-invoice-matcher,mail-suppliers,send,Supplier mailbox,external,internal\n",
    },
    {
        "format": "model_registry", "name": "Model or system registry",
        "who": "Whoever keeps your register of models or approved systems, often risk or compliance.",
        "needs": "One line for each system with its identifier in the registry and its name. Approval and the next "
                 "review date are read if the file has them.",
        "products": [
            {"product": "A registry kept in a spreadsheet or a governance tool", "steps": [
                "Open the list of registered models or systems.", "Export it, or save the sheet, as CSV.",
                "Drop the file here."]},
        ],
        "ask": "Hello,\n\nCould you send me a CSV export of our model or system registry? For each entry: its "
               "identifier, name, owner, purpose, approval status and next review date.\n\nThank you",
        "sample": "Model ID,Model name,Type,Owner,Purpose,Approval,Review due\n"
                  "M-014,Renewal pricing model,automation,Dana Okafor,Suggests a renewal price,approved,2027-06-30\n",
    },
    {
        "format": "scheduler_jobs", "name": "Scheduler export",
        "who": "Whoever runs the server or service your scheduled jobs live on.",
        "needs": "One line for each scheduled job: the job's identifier and the key of the automation it starts. "
                 "The account it runs as is read if the file has it.",
        "products": [
            {"product": "A job scheduler", "steps": [
                "Open its list of jobs or tasks.", "Export the list as CSV, with each job's run-as account.",
                "Add a column with the key of the automation each job starts.", "Drop the file here."]},
        ],
        "ask": "Hello,\n\nCould you send me a CSV of our scheduled jobs? For each: the job's identifier and name, "
               "whether it is enabled, and the account it runs as.\n\nIt is to see what starts each automation. "
               "The file stays on my computer.\n\nThank you",
        "sample": "Asset key,Job ID,Job name,State,Runs as\nname-invoice-matcher,job-0412,Nightly invoice match,enabled,svc-finance\n",
    },
    {
        "format": "platform_agents", "name": "Agent platform export",
        "who": "Whoever administers the platform your agents or bots were built on.",
        "needs": "One line for each agent with the platform's identifier for it and its name.",
        "products": [
            {"product": "An agent-building platform", "steps": [
                "Open the platform's list of agents, bots or assistants.", "Export the list as CSV.",
                "Drop the file here."]},
        ],
        "ask": "Hello,\n\nCould you send me a CSV of the agents built on our platform? For each: its identifier, "
               "name, owner, what it is for and whether it is published.\n\nThank you",
        "sample": "Agent ID,Agent name,Owner,Purpose,State\nagent-7f2,Client intake assistant,Cy Okoro,Collects details from new clients,published\n",
    },
)
BY_FORMAT = {guide["format"]: guide for guide in GUIDES}
