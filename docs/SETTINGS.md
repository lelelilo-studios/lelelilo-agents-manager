# Settings, and opening the page from a phone

## Where the settings are

The settings file is optional. Without one, every setting has its default.

```bash
mkdir -p ~/.config/lelelilo-agents-manager
cp config.example.toml ~/.config/lelelilo-agents-manager/config.toml
```

Edit the copy, then restart the service: `systemctl --user restart lelelilo-agents-manager`. The file is read
once, at start. Every key is optional, and `config.example.toml` shows the defaults: copying it as it is
changes nothing.

Two things are not in this file, because each device chooses them for itself in the page's own Settings
(in the menu; on a phone, the button at the top right): the look (Glass or Simple), and on the terminal
page the text size and whether the key pad shows. A browser remembers them; the PC does not.

## Every setting

| Key | Default | What it does |
|---|---|---|
| `port` | `7780` | The port of the page. A number that is not a port falls back to 7780 |
| `listen` | `"lan"` | `"lan"`: this PC, and devices with a private address on a network this PC is attached to. `"local"`: this PC only. See [SECURITY.md](SECURITY.md) |
| `host_names` | `[]` | Other names your devices reach this PC by, for example from your own home DNS server: `["my-pc.lan"]`. See [On a phone](#on-a-phone) |
| `access_code` | `""` | A code other devices must enter once. This PC is never asked. Empty: no code |
| `protect` | `"terminals"` | What the code guards on other devices. `"terminals"`: only terminals, the dashboard stays open. `"page"`: everything, the wiki included |
| `terminal_view` | `"local"` | Who may view a tmux session's screen and its earlier conversation, and read the log of an update. `"local"`: this PC only. `"lan"`: other devices too, after the code if there is one. `"off"`: nobody |
| `terminal_type` | `"local"` | Who may type in a session, start, rename or close one, save and restore terminals, start the full update, and add links to the wiki. Same three values. Needs `./install-terminal.sh`: see [TERMINALS.md](TERMINALS.md) |
| `terminal_autosave` | `true` | Keep the list of saved terminals in step with the open ones by itself. `false`: the list changes only when you press "Save current terminals" |
| `terminal_socket` | `""` | Where the terminal service listens. Empty: `lelelilo-agents-manager-ttyd.sock` in your login session's runtime folder (`$XDG_RUNTIME_DIR`) |
| `project_dirs` | `["~/Projects", "~/emdash/worktrees"]` | Folders whose sub-folders are projects. Build folders one or two levels inside a project (`target`, `node_modules`, and Unreal's `Intermediate`, `Saved`, `DerivedDataCache`) are sized and shown under "Biggest folders" |
| `watch_extra` | `[]` | More folders to size |
| `ignore_leftovers` | `[]` | Program names never listed under "Left behind by agents" |
| `hq_root` | `""` | Lelelilo HQ: the company's folder, whose sub-folders are its departments. See [HQ.md](HQ.md) |
| `hq_web` | `""` | Lelelilo HQ: the folder its page is installed in. Empty: no HQ link, and nothing is served at `/hq/` |
| `wiki_vault` | `""` | The wiki of saved links: the folder of an Obsidian vault. Empty: no wiki. See [WIKI.md](WIKI.md) |
| `[thresholds]` | see below | A warning level and a critical level for each health rule |

The three extras at the end are off until you name their folder. Nobody's own folders are built in.

With `terminal_type = "lan"` and no `access_code`, any device on your home network can run commands as you.
Read [SECURITY.md](SECURITY.md) before you open terminals to other devices.

## Thresholds

Each is a pair, `[warning, critical]`, under the `[thresholds]` heading of the file. A 0 switches that level
off. A pair must be two numbers.

| Key | Default | The rule |
|---|---|---|
| `main_disk_free_gb` | `[30, 12]` | Free space on the main disk falls below this many GB |
| `other_disk_free_pct` | `[5, 2]` | Free space on another drive falls below this percentage |
| `disk_eta_hours` | `[48, 8]` | The main disk is on course to be full within this many hours |
| `disk_drop_gb_10min` | `[5, 15]` | The main disk lost this many GB in 10 minutes |
| `crash_dumps_gb` | `[2, 20]` | Crash dumps on the main disk take this many GB |
| `mem_available_gb` | `[3, 1.5]` | Memory still available falls below this many GB |
| `mem_pressure_pct` | `[15, 35]` | Programs are stalled this much of the time, waiting for memory |
| `swap_used_pct` | `[50, 80]` | Swap in use |
| `ram_files_gb` | `[4, 10]` | Files in `/tmp` and `/dev/shm`, where those are held in memory (`tmpfs`) |
| `cpu_wait_pct` | `[25, 50]` | Programs are stalled this much of the time, waiting for the processor |
| `vram_used_pct` | `[90, 97]` | Graphics memory in use |
| `gpu_oom_15min` | `[1, 20]` | Graphics out-of-memory errors in 15 minutes |
| `cpu_temp_c` | `[85, 92]` | Processor temperature |
| `gpu_temp_c` | `[83, 88]` | Graphics card temperature |
| `ssd_temp_c` | `[70, 80]` | NVMe drive temperature |
| `coolant_temp_c` | `[45, 55]` | Liquid cooler temperature |
| `leftover_cores` | `[0, 1.0]` | A leftover program using this many processor cores becomes critical |
| `leftover_mem_gb` | `[0, 4]` | The same, for its memory |
| `leftover_vram_gb` | `[0, 2]` | The same, for its graphics memory |
| `idle_agent_cores` | `[1.0, 0]` | An idle agent whose programs still use this many cores |

The defaults suit a large workstation. On a small disk or with 16 GB of memory or less, lower
`main_disk_free_gb`, `mem_available_gb`, `crash_dumps_gb` and `ram_files_gb`.

## A value that is not understood

Nothing in the file can stop the program. What it does not understand falls back, and the page says so.

- **A key it does not know** is ignored, without a message.
- **A value of the wrong kind** keeps the default: a number or `true` where a word in quotes belongs, a
  list of folders with a number in it, a threshold with one number instead of two. For `listen` the default
  is `"lan"`. For `access_code` it is no code: `access_code = 4821` without quotes sets nothing.
- **A word in quotes that it does not know** falls back to the safer side: `listen` to `"local"`, `protect`
  to `"page"`, the two terminal switches to `"local"`.
- **A file that cannot be read as TOML** (a word without its quotes, the same key twice) is ignored whole.
  Every setting is then at its default, `listen = "lan"` included.

Except for an unknown key, each of these is named at the foot of the page: "Settings file: not understood,
so the default (or the safer choice) is used for: listen, port", or "Settings file: could not be read, so
every default is used" with the reason.

To see what was understood without opening the page, run this in the cloned folder:

```bash
python3 -c "from agents_manager import config; c = config.load(); print(c.get('config_error'), c['listen'], c['port'], bool(c['access_code']))"
```

The first word must be `None`. After a restart, `ss -ltn | grep 7780` shows where the page really listens:
`127.0.0.1:7780` for `"local"`, `0.0.0.0:7780` for `"lan"`.

## On a phone

Open the page from a phone or laptop on the same network. This needs `listen = "lan"`.

```bash
python3 -m agents_manager url
```

It prints every address of the page: `http://localhost:7780` first, then one line for each name in
`host_names`, then `http://<pc-name>.local:7780`, then the numeric address on each private network this PC is
attached to. The `.local` name works where the network resolves such names; the numeric address always does.

**Names.** The page answers only to names it knows: `localhost`, the PC's own name, that name with `.local`,
its numeric addresses, and what you list in `host_names`. A request for any other name is refused. That
stops other web sites from reading the page through your browser. So if your home DNS server gives this PC a
name of its own, add it: `host_names = ["my-pc.lan"]`. Only plain names count (letters, digits, dots and
dashes).

**The layout.** In a window narrower than about 980 pixels the side menu is replaced by:

- a bar on top with the app's mark and name, buttons for the wiki and for HQ when those are set up, and
  Settings;
- a slim strip with four meters under it (processor, memory, graphics card, main disk), which opens This PC;
- a bar at the bottom, in thumb reach: Agents, with a gold count when an agent waits for you; Cloud, when
  there are cloud sessions; PC; and New, when typing is allowed on that device.

Agents become stacked rows. The two views with no place in the bar are one tap away: "Past terminals" at the
foot of Agents, and the update line at the top of PC.

On the terminal page the tabs take a row of their own, and on a touch screen a pad of keys shows under the
terminal (arrows, Esc, Tab, Enter and a few more). [TERMINALS.md](TERMINALS.md) lists the keys. A phone can
also add the page to its home screen: it brings its own name and icon.

**Terminals from a phone.** With the default settings a phone sees the dashboard but no terminals. To view
sessions from it, set `terminal_view = "lan"`. To type from it, set `terminal_type = "lan"`. Read
[SECURITY.md](SECURITY.md) first, and set an `access_code`.

**If a phone cannot open the page:** check that both are on the same network, try the numeric address, and
check the PC's firewall (for example `sudo ufw status`). The port must be allowed from your network. The
Agents Manager never opens or changes a firewall itself.
