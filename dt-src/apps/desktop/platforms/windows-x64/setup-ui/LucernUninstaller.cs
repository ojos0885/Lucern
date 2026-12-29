using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Media.Effects;
using System.Windows.Media.Imaging;
using Microsoft.Win32;

namespace Lucern.Uninstaller
{
    internal static class NativeMethods
    {
        public const uint GENERIC_WRITE = 0x40000000;
        public const uint OPEN_EXISTING = 3;
        public static readonly IntPtr INVALID_HANDLE_VALUE = new IntPtr(-1);

        [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
        public static extern IntPtr CreateFileW(
            string lpFileName,
            uint dwDesiredAccess,
            uint dwShareMode,
            IntPtr lpSecurityAttributes,
            uint dwCreationDisposition,
            uint dwFlagsAndAttributes,
            IntPtr hTemplateFile);

        [DllImport("kernel32.dll", SetLastError = true)]
        [return: MarshalAs(UnmanagedType.Bool)]
        public static extern bool CloseHandle(IntPtr hObject);

        public const uint SHCNE_ASSOCCHANGED = 0x08000000;
        public const uint SHCNF_IDLIST = 0x0000;

        [DllImport("shell32.dll", SetLastError = false)]
        public static extern void SHChangeNotify(uint wEventId, uint uFlags, IntPtr dwItem1, IntPtr dwItem2);
    }

    internal static class UninstallEngine
    {
        public const string AppName = "Lucern";
        public const string ExeName = "Lucern.exe";
        public const string RegApp = @"Software\Lucern";
        public const string RegUninstall = @"Software\Microsoft\Windows\CurrentVersion\Uninstall\Lucern";
        public const string RegScheme = @"Software\Classes\lucern";
        public const string RegPdfProgId = @"Software\Classes\Lucern.PDF";
        public const string RegPdfExtOpenWith = @"Software\Classes\.pdf\OpenWithProgids";
        public const string RegRegisteredApps = @"Software\RegisteredApplications";
        public const string RegApplicationsExe = @"Software\Classes\Applications\Lucern.exe";

        private static readonly string[] KnownAppEntries = new string[]
        {
            "resources",
            "locales",
            "Lucern.exe",
            "d3dcompiler_47.dll",
            "dxcompiler.dll",
            "electron_wer.dll",
            "ffmpeg.dll",
            "vk_swiftshader.dll",
            "vulkan-1.dll",
            "chrome_100_percent.pak",
            "chrome_200_percent.pak",
            "resources.pak",
            "snapshot_blob.bin",
            "v8_context_snapshot.bin",
            "icudtl.dat",
            "vk_swiftshader_icd.json",
            "LICENSE",
            "NOTICE",
            "THIRD_PARTY_NOTICES.md",
            "LICENSES.chromium.html",
            "version",
            ".lucern-payload-manifest.json"
        };

        public static string LongPath(string p)
        {
            if (string.IsNullOrEmpty(p)) return p;
            if (p.Length >= 240 && !p.StartsWith(@"\\?\"))
            {
                if (p.StartsWith(@"\\"))
                    return @"\\?\UNC\" + p.Substring(2);
                return @"\\?\" + p;
            }
            return p;
        }

        public static string GetLocalAppDataDir()
        {
            string envLocal = Environment.GetEnvironmentVariable("LOCALAPPDATA");
            if (!string.IsNullOrWhiteSpace(envLocal)) return envLocal.Trim();
            return Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
        }

        public static bool SupportsQuitFlag()
        {
            string localAppData = GetLocalAppDataDir();
            List<string> roots = new List<string>();
            string testHome = Environment.GetEnvironmentVariable("OPEN_DEEPTUTOR_TEST_HOME");
            if (!string.IsNullOrWhiteSpace(testHome)) roots.Add(testHome.Trim());
            roots.Add(Path.Combine(localAppData, "Lucern"));
            roots.Add(Path.Combine(localAppData, "Open DeepTutor"));
            Regex rx = new Regex("\"supports_quit_flag\"\\s*:\\s*true\\b", RegexOptions.IgnoreCase);
            foreach (string root in roots)
            {
                try
                {
                    string p = Path.Combine(root, "workspace", "data", "user", ".runtime", "desktop-runtime.json");
                    if (File.Exists(p))
                    {
                        string content = File.ReadAllText(p, Encoding.UTF8);
                        if (rx.IsMatch(content))
                            return true;
                    }
                }
                catch { }
            }
            return false;
        }

        // ADR-A2: Gracefully ask Lucern to quit via --quit-if-running and wait for exclusive file lock.
        // Never forcefully terminates processes.
        public static bool GracefulStopLucern(string installDir, Action<string> logStatus)
        {
            string exePath = Path.Combine(installDir, ExeName);
            if (!File.Exists(exePath))
                return true;

            if (logStatus != null) logStatus("正在优雅退出运行中的 Lucern...");
            int maxPolls = SupportsQuitFlag() ? 96 : 10;

            try
            {
                ProcessStartInfo psi = new ProcessStartInfo();
                psi.FileName = exePath;
                psi.Arguments = "--quit-if-running";
                psi.UseShellExecute = false;
                psi.CreateNoWindow = true;
                using (Process p = Process.Start(psi))
                {
                    if (p != null)
                    {
                        p.WaitForExit(5000);
                    }
                }
            }
            catch { }

            for (int i = 0; i < maxPolls; i++)
            {
                IntPtr h = NativeMethods.CreateFileW(
                    LongPath(exePath),
                    NativeMethods.GENERIC_WRITE,
                    0,
                    IntPtr.Zero,
                    NativeMethods.OPEN_EXISTING,
                    0,
                    IntPtr.Zero);
                if (h != NativeMethods.INVALID_HANDLE_VALUE)
                {
                    NativeMethods.CloseHandle(h);
                    return true;
                }
                if (!File.Exists(exePath))
                    return true;
                Thread.Sleep(500);
            }
            return false;
        }

        private static List<string> LoadManifestEntries(string installDir)
        {
            HashSet<string> entries = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            foreach (string known in KnownAppEntries)
                entries.Add(known);

            string manifestPath = Path.Combine(installDir, ".lucern-payload-manifest.json");
            if (File.Exists(manifestPath))
            {
                try
                {
                    string raw = File.ReadAllText(manifestPath, Encoding.UTF8);
                    MatchCollection matches = Regex.Matches(raw, "\"([^\"]+)\"");
                    foreach (Match m in matches)
                    {
                        string val = m.Groups[1].Value.Trim();
                        if (val.Length > 0 && val != "entries" && val != "version" && val.IndexOf('\\') < 0 && val.IndexOf('/') < 0 && val != "." && val != "..")
                        {
                            entries.Add(val);
                        }
                    }
                }
                catch { }
            }
            return new List<string>(entries);
        }

        private static void SafeDeleteFile(string path)
        {
            try
            {
                string lp = LongPath(path);
                if (File.Exists(lp))
                {
                    File.SetAttributes(lp, FileAttributes.Normal);
                    File.Delete(lp);
                }
            }
            catch { }
        }

        private static void SafeDeleteDirectoryRecursive(string dirPath)
        {
            try
            {
                string lp = LongPath(dirPath);
                if (!Directory.Exists(lp)) return;
                foreach (string file in Directory.GetFiles(lp))
                {
                    SafeDeleteFile(file);
                }
                foreach (string sub in Directory.GetDirectories(lp))
                {
                    SafeDeleteDirectoryRecursive(sub);
                }
                Directory.Delete(lp, false);
            }
            catch { }
        }

        private static void SafeRemoveEmptyDir(string dirPath)
        {
            try
            {
                string lp = LongPath(dirPath);
                if (Directory.Exists(lp) && Directory.GetFileSystemEntries(lp).Length == 0)
                {
                    Directory.Delete(lp, false);
                }
            }
            catch { }
        }

        private static void CleanUserRootCaches(string rootDir, bool deleteLearningData, bool deleteModelCache)
        {
            if (!Directory.Exists(rootDir)) return;

            string[] cacheDirs = new string[]
            {
                "runtimes",
                "cache",
                "crashDumps",
                "GPUCache",
                "Code Cache",
                Path.Combine("Partitions", "persist_deeptutor", "Cache"),
                Path.Combine("Partitions", "persist_deeptutor", "Code Cache")
            };
            foreach (string rel in cacheDirs)
            {
                SafeDeleteDirectoryRecursive(Path.Combine(rootDir, rel));
            }

            string wsDir = Path.Combine(rootDir, "workspace");
            string wsDataDir = Path.Combine(wsDir, "data");
            string modelCacheDir = Path.Combine(wsDataDir, "model_cache");

            if (deleteModelCache)
            {
                SafeDeleteDirectoryRecursive(modelCacheDir);
            }

            if (deleteLearningData)
            {
                if (deleteModelCache)
                {
                    SafeDeleteDirectoryRecursive(wsDir);
                }
                else
                {
                    if (Directory.Exists(wsDir))
                    {
                        foreach (string entry in Directory.GetFileSystemEntries(wsDir))
                        {
                            string name = Path.GetFileName(entry);
                            if (string.Equals(name, "data", StringComparison.OrdinalIgnoreCase)) continue;
                            if (Directory.Exists(entry)) SafeDeleteDirectoryRecursive(entry);
                            else SafeDeleteFile(entry);
                        }
                    }
                    if (Directory.Exists(wsDataDir))
                    {
                        foreach (string entry in Directory.GetFileSystemEntries(wsDataDir))
                        {
                            string name = Path.GetFileName(entry);
                            if (string.Equals(name, "model_cache", StringComparison.OrdinalIgnoreCase)) continue;
                            if (Directory.Exists(entry)) SafeDeleteDirectoryRecursive(entry);
                            else SafeDeleteFile(entry);
                        }
                    }
                    SafeRemoveEmptyDir(wsDataDir);
                    SafeRemoveEmptyDir(wsDir);
                }

                SafeDeleteDirectoryRecursive(Path.Combine(rootDir, "backups"));
                SafeDeleteDirectoryRecursive(Path.Combine(rootDir, "logs"));
                SafeDeleteDirectoryRecursive(Path.Combine(rootDir, "vault"));
                SafeDeleteDirectoryRecursive(Path.Combine(rootDir, "Partitions"));
                SafeDeleteFile(Path.Combine(rootDir, "active.json"));
                SafeDeleteFile(Path.Combine(rootDir, "upgrade.json"));
                SafeDeleteFile(Path.Combine(rootDir, "window-bounds.json"));
                SafeDeleteFile(Path.Combine(rootDir, "popout-bounds.json"));
                SafeDeleteFile(Path.Combine(rootDir, "desktop-os-config.json"));
                SafeDeleteFile(Path.Combine(rootDir, "content-zoom.json"));
                SafeRemoveEmptyDir(rootDir);
            }
        }

        private static void DeleteRegTree(string subKey)
        {
            try
            {
                Registry.CurrentUser.DeleteSubKeyTree(subKey, false);
            }
            catch { }
        }

        private static void DeleteRegValue(string subKey, string valueName)
        {
            try
            {
                using (RegistryKey key = Registry.CurrentUser.OpenSubKey(subKey, true))
                {
                    if (key != null) key.DeleteValue(valueName, false);
                }
            }
            catch { }
        }

        public static bool RunUninstall(
            string installDir,
            string selfExePath,
            bool deleteLearningData,
            bool deleteModelCache,
            Action<int, string> progress,
            out string errorMessage)
        {
            errorMessage = null;
            if (progress != null) progress(10, "正在检查运行中的 Lucern 实例...");
            if (!GracefulStopLucern(installDir, delegate(string s) { if (progress != null) progress(18, s); }))
            {
                errorMessage = "Lucern 仍被占用。请从系统托盘退出 Lucern 后重试。";
                return false;
            }

            if (progress != null) progress(35, "正在移除应用程序文件（保留非程序文件）...");
            List<string> entries = LoadManifestEntries(installDir);
            foreach (string entry in entries)
            {
                if (string.Equals(entry, Path.GetFileName(selfExePath), StringComparison.OrdinalIgnoreCase))
                    continue;
                string full = Path.Combine(installDir, entry);
                if (Directory.Exists(LongPath(full)))
                    SafeDeleteDirectoryRecursive(full);
                else if (File.Exists(LongPath(full)))
                    SafeDeleteFile(full);
            }

            if (progress != null) progress(62, "正在清理快捷方式、.pdf 文件关联与 lucern:// 协议注册...");
            try
            {
                string sm = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Programs), AppName + ".lnk");
                string dk = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory), AppName + ".lnk");
                SafeDeleteFile(sm);
                SafeDeleteFile(dk);
            }
            catch { }

            DeleteRegTree(RegScheme);
            DeleteRegTree(RegPdfProgId);
            DeleteRegTree(RegApplicationsExe);
            DeleteRegValue(RegPdfExtOpenWith, "Lucern.PDF");
            DeleteRegValue(RegRegisteredApps, "Lucern");
            DeleteRegTree(RegUninstall);
            DeleteRegTree(RegApp);
            try { NativeMethods.SHChangeNotify(NativeMethods.SHCNE_ASSOCCHANGED, NativeMethods.SHCNF_IDLIST, IntPtr.Zero, IntPtr.Zero); }
            catch { }

            if (progress != null) progress(80, "正在执行分层缓存清理...");
            string localAppData = GetLocalAppDataDir();
            CleanUserRootCaches(Path.Combine(localAppData, "Lucern"), deleteLearningData, deleteModelCache);
            string odtRoot = Path.Combine(localAppData, "Open DeepTutor");
            if (File.Exists(Path.Combine(odtRoot, "active.json")))
                CleanUserRootCaches(odtRoot, deleteLearningData, deleteModelCache);
            string tarnRoot = Path.Combine(localAppData, "TARN");
            if (File.Exists(Path.Combine(tarnRoot, "active.json")))
                CleanUserRootCaches(tarnRoot, deleteLearningData, deleteModelCache);

            if (progress != null) progress(95, "正在收尾并安排移除卸载程序...");
            ScheduleSelfDelete(selfExePath, installDir);

            if (progress != null) progress(100, "卸载已完成");
            return true;
        }

        private static void ScheduleSelfDelete(string selfExePath, string installDir)
        {
            try
            {
                if (string.IsNullOrEmpty(selfExePath) || !File.Exists(selfExePath))
                    return;
                string cmd = string.Format(
                    "/C ping 127.0.0.1 -n 2 >nul & del /f /q \"{0}\" >nul 2>&1 & rmdir \"{1}\" >nul 2>&1",
                    selfExePath,
                    installDir);
                ProcessStartInfo psi = new ProcessStartInfo("cmd.exe", cmd);
                psi.UseShellExecute = false;
                psi.CreateNoWindow = true;
                psi.WindowStyle = ProcessWindowStyle.Hidden;
                Process.Start(psi);
            }
            catch { }
        }
    }

    internal sealed class UninstallWindow : Window
    {
        private readonly string _installDir;
        private readonly string _selfExe;
        private readonly bool _previewMode;
        private readonly string _previewCapturePath;
        private readonly string _version;
        private CheckBox _cbData;
        private CheckBox _cbModels;
        private StackPanel _confirmPanel;
        private StackPanel _progressPanel;
        private StackPanel _donePanel;
        private TextBlock _statusText;
        private Border _progressFill;
        private TextBlock _progressPct;
        private Button _closeBtn;

        public int ExitCode { get; private set; }

        public UninstallWindow(string installDir, string selfExe, string version, bool previewMode, string previewCapturePath)
        {
            _installDir = installDir;
            _selfExe = selfExe;
            _version = version;
            _previewMode = previewMode;
            _previewCapturePath = previewCapturePath;
            ExitCode = 0;

            Title = "卸载 Lucern · 澄灯";
            Width = 552;
            Height = 382;
            WindowStartupLocation = WindowStartupLocation.CenterScreen;
            ResizeMode = ResizeMode.NoResize;
            WindowStyle = WindowStyle.None;
            AllowsTransparency = true;
            Background = Brushes.Transparent;
            FontFamily = new FontFamily("Microsoft YaHei UI, Segoe UI, sans-serif");
            TextOptions.SetTextFormattingMode(this, TextFormattingMode.Ideal);
            RenderOptions.SetBitmapScalingMode(this, BitmapScalingMode.HighQuality);

            BuildUi();
            Loaded += OnLoaded;
        }

        private void OnLoaded(object sender, RoutedEventArgs e)
        {
            if (!string.IsNullOrEmpty(_previewCapturePath))
            {
                System.Windows.Threading.DispatcherTimer t = new System.Windows.Threading.DispatcherTimer { Interval = TimeSpan.FromMilliseconds(350) };
                t.Tick += delegate
                {
                    t.Stop();
                    try
                    {
                        UpdateLayout();
                        double dpiScale = 2.0;
                        RenderTargetBitmap rtb = new RenderTargetBitmap(
                            (int)Math.Round(ActualWidth * dpiScale),
                            (int)Math.Round(ActualHeight * dpiScale),
                            96.0 * dpiScale, 96.0 * dpiScale, PixelFormats.Pbgra32);
                        rtb.Render(this);
                        PngBitmapEncoder enc = new PngBitmapEncoder();
                        enc.Frames.Add(BitmapFrame.Create(rtb));
                        string dir = Path.GetDirectoryName(_previewCapturePath);
                        if (!string.IsNullOrEmpty(dir)) Directory.CreateDirectory(dir);
                        using (FileStream fs = File.Create(_previewCapturePath)) { enc.Save(fs); }
                    }
                    catch { }
                    Close();
                };
                t.Start();
            }
        }

        private static SolidColorBrush BrushOf(string hex)
        {
            SolidColorBrush b = (SolidColorBrush)new BrushConverter().ConvertFromString(hex);
            b.Freeze();
            return b;
        }

        private static BitmapImage LoadResourceBitmap(string resName)
        {
            try
            {
                using (Stream s = Assembly.GetExecutingAssembly().GetManifestResourceStream(resName))
                {
                    if (s == null) return null;
                    BitmapImage img = new BitmapImage();
                    img.BeginInit();
                    img.CacheOption = BitmapCacheOption.OnLoad;
                    img.StreamSource = s;
                    img.EndInit();
                    img.Freeze();
                    return img;
                }
            }
            catch { return null; }
        }

        private void BuildUi()
        {
            Border shadowHost = new Border();
            shadowHost.Margin = new Thickness(16);
            shadowHost.CornerRadius = new CornerRadius(14);
            shadowHost.Background = BrushOf("#FAF6F0");
            shadowHost.BorderBrush = BrushOf("#DDD4C7");
            shadowHost.BorderThickness = new Thickness(1);
            shadowHost.Effect = new DropShadowEffect
            {
                BlurRadius = 22,
                ShadowDepth = 6,
                Opacity = 0.20,
                Color = (Color)ColorConverter.ConvertFromString("#1A140F")
            };

            Grid root = new Grid();
            root.RowDefinitions.Add(new RowDefinition { Height = new GridLength(42) });
            root.RowDefinitions.Add(new RowDefinition { Height = new GridLength(1, GridUnitType.Star) });

            // Title bar
            Border titleBar = new Border();
            titleBar.Background = BrushOf("#FAF6F0");
            titleBar.BorderBrush = BrushOf("#ECE4D8");
            titleBar.BorderThickness = new Thickness(0, 0, 0, 1);
            titleBar.CornerRadius = new CornerRadius(14, 14, 0, 0);
            titleBar.MouseLeftButtonDown += delegate(object s, MouseButtonEventArgs e)
            {
                if (e.ButtonState == MouseButtonState.Pressed) DragMove();
            };

            DockPanel titleDock = new DockPanel();
            titleDock.Margin = new Thickness(16, 0, 10, 0);
            titleDock.VerticalAlignment = VerticalAlignment.Center;

            StackPanel brandRow = new StackPanel { Orientation = Orientation.Horizontal, VerticalAlignment = VerticalAlignment.Center };
            BitmapImage mark = LoadResourceBitmap("mark.png");
            if (mark != null)
            {
                Image img = new Image { Source = mark, Width = 18, Height = 18, Margin = new Thickness(0, 0, 8, 0) };
                brandRow.Children.Add(img);
            }
            brandRow.Children.Add(new TextBlock
            {
                Text = "卸载 Lucern · 澄灯",
                FontSize = 13,
                FontWeight = FontWeights.SemiBold,
                Foreground = BrushOf("#1C1814"),
                VerticalAlignment = VerticalAlignment.Center
            });
            Border verPill = new Border
            {
                Background = BrushOf("#EFE7DB"),
                CornerRadius = new CornerRadius(10),
                Padding = new Thickness(8, 2, 8, 2),
                Margin = new Thickness(8, 0, 0, 0),
                VerticalAlignment = VerticalAlignment.Center,
                Child = new TextBlock { Text = "v" + _version, FontSize = 10.5, Foreground = BrushOf("#6E6256") }
            };
            brandRow.Children.Add(verPill);
            DockPanel.SetDock(brandRow, Dock.Left);
            titleDock.Children.Add(brandRow);

            _closeBtn = new Button
            {
                Content = "×",
                Width = 28,
                Height = 28,
                FontSize = 15,
                Background = Brushes.Transparent,
                BorderThickness = new Thickness(0),
                Foreground = BrushOf("#6E6256"),
                Cursor = Cursors.Hand,
                HorizontalAlignment = HorizontalAlignment.Right
            };
            _closeBtn.Click += delegate { Close(); };
            DockPanel.SetDock(_closeBtn, Dock.Right);
            titleDock.Children.Add(_closeBtn);
            titleBar.Child = titleDock;
            Grid.SetRow(titleBar, 0);
            root.Children.Add(titleBar);

            // Body container
            Grid body = new Grid { Margin = new Thickness(26, 20, 26, 22) };
            Grid.SetRow(body, 1);

            // Panel 1: Confirm + Unchecked-by-default data options
            _confirmPanel = new StackPanel();
            _confirmPanel.Children.Add(new TextBlock
            {
                Text = "卸载桌面程序，学习笔记默认保留",
                FontSize = 18,
                FontWeight = FontWeights.Bold,
                Foreground = BrushOf("#1A1714"),
                Margin = new Thickness(0, 0, 0, 6)
            });
            _confirmPanel.Children.Add(new TextBlock
            {
                Text = "可重建运行时与缓存会自动清理；你的笔记、错题、知识库与离线模型默认完整保留。",
                FontSize = 12,
                Foreground = BrushOf("#675C50"),
                TextWrapping = TextWrapping.Wrap,
                LineHeight = 18,
                Margin = new Thickness(0, 0, 0, 14)
            });

            Border optionsCard = new Border
            {
                Background = BrushOf("#FFFDF9"),
                BorderBrush = BrushOf("#E4DBCE"),
                BorderThickness = new Thickness(1),
                CornerRadius = new CornerRadius(10),
                Padding = new Thickness(14, 12, 14, 12),
                Margin = new Thickness(0, 0, 0, 16)
            };
            StackPanel optStack = new StackPanel();
            _cbData = new CheckBox
            {
                Content = "同时删除我的学习数据（笔记、错题、知识库与设置）",
                IsChecked = false,
                FontSize = 12,
                Foreground = BrushOf("#2F2924"),
                Margin = new Thickness(0, 0, 0, 10)
            };
            _cbModels = new CheckBox
            {
                Content = "删除已下载的离线 AI 模型与语音包",
                IsChecked = false,
                FontSize = 12,
                Foreground = BrushOf("#2F2924")
            };
            optStack.Children.Add(_cbData);
            optStack.Children.Add(_cbModels);
            optionsCard.Child = optStack;
            _confirmPanel.Children.Add(optionsCard);

            _confirmPanel.Children.Add(new TextBlock
            {
                Text = "安装目录：" + _installDir,
                FontSize = 11,
                Foreground = BrushOf("#85796C"),
                TextTrimming = TextTrimming.CharacterEllipsis,
                Margin = new Thickness(0, 0, 0, 18)
            });

            DockPanel btnRow = new DockPanel();
            Button cancelBtn = MakeButton("取消", "#FAF6F0", "#3A332C", "#D6CBBF", 104);
            cancelBtn.Click += delegate { Close(); };
            Button okBtn = MakeButton("确认卸载", "#B93D22", "#FFFFFF", "#B93D22", 124);
            okBtn.Margin = new Thickness(10, 0, 0, 0);
            okBtn.Click += delegate { StartUninstall(); };

            StackPanel rightBtns = new StackPanel { Orientation = Orientation.Horizontal, HorizontalAlignment = HorizontalAlignment.Right };
            rightBtns.Children.Add(cancelBtn);
            rightBtns.Children.Add(okBtn);
            btnRow.Children.Add(rightBtns);
            _confirmPanel.Children.Add(btnRow);
            body.Children.Add(_confirmPanel);

            // Panel 2: Progress
            _progressPanel = new StackPanel { Visibility = Visibility.Collapsed, VerticalAlignment = VerticalAlignment.Center };
            _progressPanel.Children.Add(new TextBlock
            {
                Text = "正在卸载 Lucern · 澄灯",
                FontSize = 18,
                FontWeight = FontWeights.Bold,
                Foreground = BrushOf("#1A1714"),
                Margin = new Thickness(0, 0, 0, 10)
            });
            DockPanel pLabelRow = new DockPanel { Margin = new Thickness(0, 0, 0, 10) };
            _statusText = new TextBlock { Text = "正在准备卸载...", FontSize = 12.5, Foreground = BrushOf("#4B4239") };
            _progressPct = new TextBlock { Text = "0%", FontSize = 12.5, FontWeight = FontWeights.Bold, Foreground = BrushOf("#C04A26"), HorizontalAlignment = HorizontalAlignment.Right };
            DockPanel.SetDock(_statusText, Dock.Left);
            DockPanel.SetDock(_progressPct, Dock.Right);
            pLabelRow.Children.Add(_statusText);
            pLabelRow.Children.Add(_progressPct);
            _progressPanel.Children.Add(pLabelRow);

            Border track = new Border
            {
                Height = 8,
                CornerRadius = new CornerRadius(4),
                Background = BrushOf("#EAE0D3"),
                HorizontalAlignment = HorizontalAlignment.Stretch
            };
            _progressFill = new Border
            {
                Height = 8,
                Width = 0,
                CornerRadius = new CornerRadius(4),
                Background = BrushOf("#C04A26"),
                HorizontalAlignment = HorizontalAlignment.Left
            };
            track.Child = _progressFill;
            _progressPanel.Children.Add(track);
            body.Children.Add(_progressPanel);

            // Panel 3: Done
            _donePanel = new StackPanel { Visibility = Visibility.Collapsed, VerticalAlignment = VerticalAlignment.Center, HorizontalAlignment = HorizontalAlignment.Center };
            _donePanel.Children.Add(new TextBlock
            {
                Text = "Lucern 已卸载完成",
                FontSize = 19,
                FontWeight = FontWeights.Bold,
                Foreground = BrushOf("#1A1714"),
                HorizontalAlignment = HorizontalAlignment.Center,
                Margin = new Thickness(0, 0, 0, 8)
            });
            _donePanel.Children.Add(new TextBlock
            {
                Text = "未勾选的学习数据与离线模型均已完整保留在本地。",
                FontSize = 12.5,
                Foreground = BrushOf("#675C50"),
                HorizontalAlignment = HorizontalAlignment.Center,
                Margin = new Thickness(0, 0, 0, 22)
            });
            Button doneBtn = MakeButton("关闭窗口", "#C04A26", "#FFFFFF", "#C04A26", 136);
            doneBtn.Click += delegate { Close(); };
            _donePanel.Children.Add(doneBtn);
            body.Children.Add(_donePanel);

            root.Children.Add(body);
            shadowHost.Child = root;
            Content = shadowHost;
        }

        private static Button MakeButton(string text, string bgHex, string fgHex, string borderHex, double width)
        {
            Button btn = new Button();
            btn.Content = text;
            btn.Width = width;
            btn.Height = 38;
            btn.FontSize = 13;
            btn.FontWeight = FontWeights.SemiBold;
            btn.Foreground = BrushOf(fgHex);
            btn.Background = BrushOf(bgHex);
            btn.BorderBrush = BrushOf(borderHex);
            btn.BorderThickness = new Thickness(1);
            btn.Cursor = Cursors.Hand;

            ControlTemplate tpl = new ControlTemplate(typeof(Button));
            FrameworkElementFactory bd = new FrameworkElementFactory(typeof(Border));
            bd.SetValue(Border.BackgroundProperty, new TemplateBindingExtension(Button.BackgroundProperty));
            bd.SetValue(Border.BorderBrushProperty, new TemplateBindingExtension(Button.BorderBrushProperty));
            bd.SetValue(Border.BorderThicknessProperty, new TemplateBindingExtension(Button.BorderThicknessProperty));
            bd.SetValue(Border.CornerRadiusProperty, new CornerRadius(9));
            FrameworkElementFactory cp = new FrameworkElementFactory(typeof(ContentPresenter));
            cp.SetValue(ContentPresenter.HorizontalAlignmentProperty, HorizontalAlignment.Center);
            cp.SetValue(ContentPresenter.VerticalAlignmentProperty, VerticalAlignment.Center);
            bd.AppendChild(cp);
            tpl.VisualTree = bd;
            btn.Template = tpl;
            return btn;
        }

        private void StartUninstall()
        {
            if (_previewMode)
            {
                _confirmPanel.Visibility = Visibility.Collapsed;
                _donePanel.Visibility = Visibility.Visible;
                return;
            }
            bool delData = _cbData.IsChecked == true;
            bool delModels = _cbModels.IsChecked == true;
            _confirmPanel.Visibility = Visibility.Collapsed;
            _progressPanel.Visibility = Visibility.Visible;
            _closeBtn.Visibility = Visibility.Collapsed;

            Thread worker = new Thread(delegate()
            {
                string err;
                bool ok = UninstallEngine.RunUninstall(
                    _installDir,
                    _selfExe,
                    delData,
                    delModels,
                    delegate(int pct, string msg)
                    {
                        Dispatcher.BeginInvoke(new Action(delegate()
                        {
                            _statusText.Text = msg;
                            _progressPct.Text = pct + "%";
                            _progressFill.Width = 468.0 * pct / 100.0;
                        }));
                    },
                    out err);

                Dispatcher.BeginInvoke(new Action(delegate()
                {
                    _closeBtn.Visibility = Visibility.Visible;
                    if (ok)
                    {
                        _progressPanel.Visibility = Visibility.Collapsed;
                        _donePanel.Visibility = Visibility.Visible;
                    }
                    else
                    {
                        ExitCode = 2;
                        MessageBox.Show(this, err ?? "卸载未完成。", "Lucern 卸载", MessageBoxButton.OK, MessageBoxImage.Error);
                        Close();
                    }
                }));
            });
            worker.IsBackground = true;
            worker.Start();
        }
    }

    public static class Program
    {
        [STAThread]
        public static int Main(string[] args)
        {
            // Must run before any System.IO path API: enable \\?\ long paths for deep runtime trees.
            AppContext.SetSwitch("Switch.System.IO.UseLegacyPathHandling", false);
            AppContext.SetSwitch("Switch.System.IO.BlockLongPaths", false);
            bool silent = false;
            bool preview = false;
            string overrideDir = null;
            string previewCapturePath = null;

            foreach (string raw in args)
            {
                if (string.Equals(raw, "/S", StringComparison.OrdinalIgnoreCase))
                    silent = true;
                else if (string.Equals(raw, "--preview", StringComparison.OrdinalIgnoreCase))
                    preview = true;
                else if (raw.StartsWith("--dir=", StringComparison.OrdinalIgnoreCase))
                    overrideDir = raw.Substring(6).Trim('"');
                else if (raw.StartsWith("--preview-capture=", StringComparison.OrdinalIgnoreCase))
                    previewCapturePath = raw.Substring(18).Trim('"');
            }

            string selfExe = Assembly.GetExecutingAssembly().Location;
            string installDir = !string.IsNullOrEmpty(overrideDir) ? overrideDir : Path.GetDirectoryName(selfExe);
            string version = "1.4.11";
            try
            {
                object[] attrs = Assembly.GetExecutingAssembly().GetCustomAttributes(typeof(AssemblyInformationalVersionAttribute), false);
                if (attrs.Length > 0)
                    version = ((AssemblyInformationalVersionAttribute)attrs[0]).InformationalVersion;
            }
            catch { }

            if (silent && !preview)
            {
                // Silent mode NEVER deletes learning data or downloaded offline AI models!
                string err;
                bool ok = UninstallEngine.RunUninstall(installDir, selfExe, false, false, null, out err);
                return ok ? 0 : 2;
            }

            Application app = new Application();
            UninstallWindow win = new UninstallWindow(installDir, selfExe, version, preview, previewCapturePath);
            app.Run(win);
            return win.ExitCode;
        }
    }
}
