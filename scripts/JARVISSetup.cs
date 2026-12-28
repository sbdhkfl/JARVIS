using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Win32;

namespace JarvisSetup
{
    internal static class Program
    {
        [STAThread]
        private static int Main(string[] args)
        {
            bool silent = false;
            bool desktopShortcut = true;
            bool startMenuShortcut = true;
            bool registry = true;
            bool launch = true;
            string installDir = null;
            for (int i = 0; i < args.Length; i++)
            {
                string arg = args[i];
                if (arg == "--silent") silent = true;
                else if (arg == "--no-desktop-shortcut") desktopShortcut = false;
                else if (arg == "--no-start-menu-shortcut") startMenuShortcut = false;
                else if (arg == "--no-registry") registry = false;
                else if (arg == "--no-launch") launch = false;
                else if (arg == "--dir" && i + 1 < args.Length)
                {
                    i++;
                    installDir = Path.GetFullPath(args[i]);
                }
                else if (arg == "--help" || arg == "/?")
                {
                    MessageBox.Show(
                        "Usage: JARVIS-Setup-2.0.exe [--silent] [--dir PATH]\n" +
                        "[--no-desktop-shortcut] [--no-start-menu-shortcut] [--no-registry] [--no-launch]",
                        "JARVIS Setup",
                        MessageBoxButtons.OK,
                        MessageBoxIcon.Information);
                    return 0;
                }
            }
            if (string.IsNullOrEmpty(installDir)) installDir = Installer.DefaultInstallDir();

            if (silent)
            {
                string warning;
                string error;
                if (!Installer.Install(installDir, desktopShortcut, startMenuShortcut, registry, null, out warning, out error))
                {
                    try
                    {
                        string log = Path.Combine(Path.GetDirectoryName(Application.ExecutablePath), "jarvis-install-error.log");
                        File.WriteAllText(log, error + Environment.NewLine);
                    }
                    catch
                    {
                    }
                    return 1;
                }
                if (launch) Installer.Launch(installDir);
                return 0;
            }

            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            Application.Run(new SetupForm(installDir, desktopShortcut, startMenuShortcut, registry, launch));
            return 0;
        }
    }

    internal static class Installer
    {
        private static bool IsDirectoryWritable(string directory)
        {
            try
            {
                Directory.CreateDirectory(directory);
                string probe = Path.Combine(directory, ".jarvis-install-write-test-" + Guid.NewGuid().ToString("N"));
                File.WriteAllText(probe, "ok");
                File.Delete(probe);
                return true;
            }
            catch
            {
                return false;
            }
        }

        public static string DefaultInstallDir()
        {
            string local = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
            if (!string.IsNullOrEmpty(local))
            {
                string programs = Path.Combine(local, "Programs");
                if (IsDirectoryWritable(programs))
                {
                    return Path.Combine(programs, "JARVIS");
                }
            }
            string setupDir = Path.GetDirectoryName(Application.ExecutablePath);
            if (!string.IsNullOrEmpty(setupDir) && IsDirectoryWritable(setupDir))
            {
                return Path.Combine(setupDir, "JARVIS-Installed");
            }
            string profile = Environment.GetFolderPath(Environment.SpecialFolder.UserProfile);
            return Path.Combine(profile, "JARVIS-Installed");
        }

        private static void ExtractPayload(string installDir, Action<int> progress, out string error)
        {
            error = null;
            try
            {
                Assembly assembly = Assembly.GetExecutingAssembly();
                string resourceName = null;
                foreach (string name in assembly.GetManifestResourceNames())
                {
                    if (name.EndsWith("jarvis_payload.zip", StringComparison.OrdinalIgnoreCase))
                    {
                        resourceName = name;
                        break;
                    }
                }
                if (resourceName == null) throw new InvalidOperationException("Installer payload is missing.");
                using (Stream resource = assembly.GetManifestResourceStream(resourceName))
                using (ZipArchive archive = new ZipArchive(resource, ZipArchiveMode.Read))
                {
                    string root = Path.GetFullPath(installDir).TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar)
                        + Path.DirectorySeparatorChar;
                    Directory.CreateDirectory(root);
                    long total = 0;
                    foreach (ZipArchiveEntry entry in archive.Entries)
                    {
                        if (!string.IsNullOrEmpty(entry.Name)) total += entry.Length;
                    }
                    if (total < 1) total = 1;
                    long done = 0;
                    int lastPct = -1;
                    byte[] buffer = new byte[81920];
                    foreach (ZipArchiveEntry entry in archive.Entries)
                    {
                        string relative = entry.FullName.Replace('/', Path.DirectorySeparatorChar);
                        if (string.IsNullOrEmpty(relative)) continue;
                        string destination = Path.GetFullPath(Path.Combine(installDir, relative));
                        if (!destination.StartsWith(root, StringComparison.OrdinalIgnoreCase))
                        {
                            throw new InvalidOperationException("Invalid path in installer payload: " + entry.FullName);
                        }
                        if (relative.EndsWith(Path.DirectorySeparatorChar.ToString()))
                        {
                            Directory.CreateDirectory(destination);
                            continue;
                        }
                        string parent = Path.GetDirectoryName(destination);
                        if (!string.IsNullOrEmpty(parent)) Directory.CreateDirectory(parent);
                        using (Stream input = entry.Open())
                        using (FileStream output = new FileStream(destination, FileMode.Create, FileAccess.Write, FileShare.None))
                        {
                            int read;
                            while ((read = input.Read(buffer, 0, buffer.Length)) > 0)
                            {
                                output.Write(buffer, 0, read);
                                done += read;
                                int pct = (int)Math.Min(100, done * 100 / total);
                                if (progress != null && pct != lastPct)
                                {
                                    lastPct = pct;
                                    progress(pct);
                                }
                            }
                        }
                    }
                }
                if (progress != null) progress(100);
            }
            catch (Exception ex)
            {
                error = ex.Message;
            }
        }

        private static void CreateShortcut(string linkPath, string targetPath, string workingDirectory)
        {
            Type shellType = Type.GetTypeFromProgID("WScript.Shell");
            if (shellType == null) throw new InvalidOperationException("Windows Script Host is unavailable.");
            object shell = Activator.CreateInstance(shellType);
            object shortcut = shellType.InvokeMember(
                "CreateShortcut",
                BindingFlags.InvokeMethod,
                null,
                shell,
                new object[] { linkPath });
            Type shortcutType = shortcut.GetType();
            shortcutType.InvokeMember("TargetPath", BindingFlags.SetProperty, null, shortcut, new object[] { targetPath });
            shortcutType.InvokeMember("WorkingDirectory", BindingFlags.SetProperty, null, shortcut, new object[] { workingDirectory });
            shortcutType.InvokeMember("IconLocation", BindingFlags.SetProperty, null, shortcut, new object[] { targetPath + ",0" });
            shortcutType.InvokeMember("Save", BindingFlags.InvokeMethod, null, shortcut, null);
        }

        private static void WriteUninstaller(string installDir)
        {
            string script =
                "$ErrorActionPreference = 'SilentlyContinue'\r\n" +
                "$dir = Split-Path -Parent $MyInvocation.MyCommand.Path\r\n" +
                "$desktop = [Environment]::GetFolderPath('DesktopDirectory')\r\n" +
                "$startMenu = [Environment]::GetFolderPath('Programs')\r\n" +
                "Remove-Item -LiteralPath (Join-Path $desktop 'JARVIS.lnk') -Force\r\n" +
                "Remove-Item -LiteralPath (Join-Path $startMenu 'JARVIS.lnk') -Force\r\n" +
                "Remove-Item -Path 'HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\JARVIS' -Recurse -Force\r\n" +
                "Start-Process -FilePath $env:ComSpec -ArgumentList '/c','ping','127.0.0.1','-n','2','>nul','&','rmdir','/s','/q',('\"' + $dir + '\"') -WindowStyle Hidden\r\n";
            File.WriteAllText(Path.Combine(installDir, "uninstall.ps1"), script);
        }

        private static void RegisterUninstall(string installDir, string exePath)
        {
            string uninstallScript = Path.Combine(installDir, "uninstall.ps1");
            string powershell = Path.Combine(
                Environment.GetFolderPath(Environment.SpecialFolder.System),
                "WindowsPowerShell\\v1.0\\powershell.exe");
            if (!File.Exists(powershell)) powershell = "powershell.exe";
            using (RegistryKey key = Registry.CurrentUser.CreateSubKey(
                @"Software\Microsoft\Windows\CurrentVersion\Uninstall\JARVIS"))
            {
                if (key == null) throw new InvalidOperationException("Could not create the uninstall registry key.");
                key.SetValue("DisplayName", "JARVIS 2.0");
                key.SetValue("DisplayVersion", "2.0.0");
                key.SetValue("Publisher", "JARVIS");
                key.SetValue("InstallLocation", installDir);
                key.SetValue("DisplayIcon", exePath + ",0");
                key.SetValue("UninstallString", "\"" + powershell + "\" -NoProfile -ExecutionPolicy Bypass -File \"" + uninstallScript + "\"");
                key.SetValue("NoModify", 1, RegistryValueKind.DWord);
                key.SetValue("NoRepair", 1, RegistryValueKind.DWord);
            }
        }

        public static bool Install(
            string installDir,
            bool desktopShortcut,
            bool startMenuShortcut,
            bool registry,
            Action<int> progress,
            out string warning,
            out string error)
        {
            warning = "";
            error = null;
            try
            {
                installDir = Path.GetFullPath(installDir);
            }
            catch (Exception ex)
            {
                error = "Invalid install folder: " + ex.Message;
                return false;
            }
            string extractError;
            ExtractPayload(installDir, progress, out extractError);
            if (extractError != null)
            {
                error = "Could not install JARVIS: " + extractError;
                return false;
            }
            string exePath = Path.Combine(installDir, "JARVIS.exe");
            if (!File.Exists(exePath))
            {
                error = "The installer payload did not contain JARVIS.exe.";
                return false;
            }
            try
            {
                WriteUninstaller(installDir);
            }
            catch (Exception ex)
            {
                warning += "Uninstaller not written: " + ex.Message + Environment.NewLine;
            }
            if (desktopShortcut)
            {
                try
                {
                    string desktop = Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory);
                    CreateShortcut(Path.Combine(desktop, "JARVIS.lnk"), exePath, installDir);
                }
                catch (Exception ex)
                {
                    warning += "Desktop shortcut not created: " + ex.Message + Environment.NewLine;
                }
            }
            if (startMenuShortcut)
            {
                try
                {
                    string programs = Environment.GetFolderPath(Environment.SpecialFolder.Programs);
                    CreateShortcut(Path.Combine(programs, "JARVIS.lnk"), exePath, installDir);
                }
                catch (Exception ex)
                {
                    warning += "Start Menu shortcut not created: " + ex.Message + Environment.NewLine;
                }
            }
            if (registry)
            {
                try
                {
                    RegisterUninstall(installDir, exePath);
                }
                catch (Exception ex)
                {
                    warning += "Uninstall entry not registered: " + ex.Message + Environment.NewLine;
                }
            }
            return true;
        }

        public static void Launch(string installDir)
        {
            try
            {
                string exePath = Path.Combine(installDir, "JARVIS.exe");
                if (!File.Exists(exePath)) return;
                ProcessStartInfo info = new ProcessStartInfo(exePath);
                info.WorkingDirectory = installDir;
                info.UseShellExecute = true;
                System.Diagnostics.Process.Start(info);
            }
            catch
            {
            }
        }
    }

    internal sealed class SetupForm : Form
    {
        private readonly string _installDir;
        private bool _desktopShortcut;
        private bool _startMenuShortcut;
        private readonly bool _registry;
        private bool _launch;
        private readonly TextBox _folderText;
        private readonly ProgressBar _progress;
        private readonly Label _status;
        private readonly Button _installButton;
        private readonly Button _browseButton;
        private readonly Button _closeButton;
        private bool _installing;

        public SetupForm(
            string installDir,
            bool desktopShortcut,
            bool startMenuShortcut,
            bool registry,
            bool launch)
        {
            _installDir = installDir;
            _desktopShortcut = desktopShortcut;
            _startMenuShortcut = startMenuShortcut;
            _registry = registry;
            _launch = launch;
            Text = "JARVIS Setup 2.0";
            ClientSize = new Size(560, 340);
            FormBorderStyle = FormBorderStyle.FixedDialog;
            MaximizeBox = false;
            MinimizeBox = false;
            StartPosition = FormStartPosition.CenterScreen;
            Font = new Font("Segoe UI", 9F);

            Label title = new Label();
            title.Text = "Install JARVIS";
            title.Font = new Font("Segoe UI Semibold", 16F, FontStyle.Bold);
            title.AutoSize = true;
            title.Location = new Point(24, 20);
            Controls.Add(title);

            Label subtitle = new Label();
            subtitle.Text = "Installs the desktop app to your user folder. No administrator rights are required.";
            subtitle.AutoSize = false;
            subtitle.Location = new Point(26, 58);
            subtitle.Size = new Size(505, 36);
            Controls.Add(subtitle);

            Label folderLabel = new Label();
            folderLabel.Text = "Install folder:";
            folderLabel.AutoSize = true;
            folderLabel.Location = new Point(26, 102);
            Controls.Add(folderLabel);

            _folderText = new TextBox();
            _folderText.Text = installDir;
            _folderText.Location = new Point(26, 124);
            _folderText.Size = new Size(420, 24);
            Controls.Add(_folderText);

            _browseButton = new Button();
            _browseButton.Text = "Browse...";
            _browseButton.Location = new Point(454, 122);
            _browseButton.Size = new Size(78, 28);
            _browseButton.Click += delegate
            {
                using (FolderBrowserDialog dialog = new FolderBrowserDialog())
                {
                    dialog.SelectedPath = _folderText.Text;
                    if (dialog.ShowDialog(this) == DialogResult.OK) _folderText.Text = dialog.SelectedPath;
                }
            };
            Controls.Add(_browseButton);

            CheckBox desktop = new CheckBox();
            desktop.Text = "Create Desktop shortcut";
            desktop.Checked = desktopShortcut;
            desktop.AutoSize = true;
            desktop.Location = new Point(26, 162);
            Controls.Add(desktop);

            CheckBox startMenu = new CheckBox();
            startMenu.Text = "Create Start Menu shortcut";
            startMenu.Checked = startMenuShortcut;
            startMenu.AutoSize = true;
            startMenu.Location = new Point(26, 186);
            Controls.Add(startMenu);

            CheckBox launchBox = new CheckBox();
            launchBox.Text = "Launch JARVIS when setup finishes";
            launchBox.Checked = launch;
            launchBox.AutoSize = true;
            launchBox.Location = new Point(26, 210);
            Controls.Add(launchBox);
            _desktopShortcut = desktopShortcut;
            _startMenuShortcut = startMenuShortcut;
            _launch = launch;
            desktop.Tag = "desktop";
            startMenu.Tag = "startMenu";
            launchBox.Tag = "launch";

            _progress = new ProgressBar();
            _progress.Location = new Point(26, 246);
            _progress.Size = new Size(506, 18);
            _progress.Minimum = 0;
            _progress.Maximum = 100;
            Controls.Add(_progress);

            _status = new Label();
            _status.Text = "Ready to install.";
            _status.AutoSize = false;
            _status.Location = new Point(26, 270);
            _status.Size = new Size(320, 22);
            Controls.Add(_status);

            _installButton = new Button();
            _installButton.Text = "Install";
            _installButton.Location = new Point(356, 292);
            _installButton.Size = new Size(84, 30);
            _installButton.Click += delegate
            {
                _desktopShortcut = desktop.Checked;
                _startMenuShortcut = startMenu.Checked;
                _launch = launchBox.Checked;
                StartInstall();
            };
            Controls.Add(_installButton);

            _closeButton = new Button();
            _closeButton.Text = "Close";
            _closeButton.Location = new Point(448, 292);
            _closeButton.Size = new Size(84, 30);
            _closeButton.Click += delegate { Close(); };
            Controls.Add(_closeButton);

            FormClosing += delegate(object sender, FormClosingEventArgs e)
            {
                if (_installing) e.Cancel = true;
            };
        }

        private void SetProgress(int value)
        {
            if (IsDisposed) return;
            _progress.Value = Math.Max(0, Math.Min(100, value));
        }

        private void StartInstall()
        {
            if (_installing) return;
            _installing = true;
            _installButton.Enabled = false;
            _browseButton.Enabled = false;
            _folderText.Enabled = false;
            _closeButton.Enabled = false;
            _status.Text = "Installing...";
            _progress.Value = 0;
            string target = _folderText.Text.Trim();
            Thread worker = new Thread(delegate()
            {
                string warning;
                string error;
                bool ok = Installer.Install(
                    target,
                    _desktopShortcut,
                    _startMenuShortcut,
                    _registry,
                    delegate(int pct) { BeginInvoke((Action)delegate { SetProgress(pct); }); },
                    out warning,
                    out error);
                BeginInvoke((Action)delegate { FinishInstall(ok, warning, error, target); });
            });
            worker.IsBackground = true;
            worker.Start();
        }

        private void FinishInstall(bool ok, string warning, string error, string target)
        {
            _installing = false;
            if (!ok)
            {
                _status.Text = "Installation failed.";
                _installButton.Enabled = true;
                _browseButton.Enabled = true;
                _folderText.Enabled = true;
                _closeButton.Enabled = true;
                MessageBox.Show(this, error, "JARVIS Setup", MessageBoxButtons.OK, MessageBoxIcon.Error);
                return;
            }
            _progress.Value = 100;
            _status.Text = "Installed.";
            if (_launch) Installer.Launch(Path.GetFullPath(target));
            string message = "JARVIS was installed to:\n" + Path.GetFullPath(target);
            if (!string.IsNullOrEmpty(warning)) message += "\n\nWarnings:\n" + warning;
            MessageBox.Show(this, message, "JARVIS Setup", MessageBoxButtons.OK, MessageBoxIcon.Information);
            Close();
        }
    }
}
