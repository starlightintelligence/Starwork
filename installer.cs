// Starwork Installer — Custom WPF self-extracting installer
// with Starlight dark theme (deep navy #0d1428, accent blue #6d8cc0).
//
// The starwork-app.exe and starwork.exe payloads are appended to this exe.
// At runtime, the installer reads its own file to extract them.
//
// Usage:
//   Starwork-Setup.exe          — GUI install
//   Starwork-Setup.exe /S       — Silent install (for auto-updates)
//       /norestart              — do not open Starwork afterwards
//       /background             — open it in the tray, without the splash screen
//   Starwork-Setup.exe /uninstall — GUI uninstall
//   Starwork-Setup.exe /uninstall /S — Silent uninstall

using System;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Media.Animation;
using System.Windows.Media.Effects;
using System.Windows.Threading;
using Microsoft.Win32;

class Installer
{
    // --- Brand colors ---
    static readonly Color BG = Color.FromRgb(0x0d, 0x14, 0x28);
    static readonly Color BG_CARD = Color.FromRgb(0x18, 0x23, 0x3d);
    static readonly Color ACCENT = Color.FromRgb(0x6d, 0x8c, 0xc0);
    static readonly Color ACCENT_BRIGHT = Color.FromRgb(0x9d, 0xb8, 0xe8);
    static readonly Color TEXT = Color.FromRgb(0xe8, 0xed, 0xf5);
    static readonly Color TEXT_DIM = Color.FromRgb(0x8f, 0xa0, 0xba);
    static readonly Color PRIMARY = Color.FromRgb(0xc9, 0xd9, 0xf1);
    static readonly Color PRIMARY_INK = Color.FromRgb(0x10, 0x1a, 0x2c);
    static readonly Color LINE = Color.FromRgb(0x27, 0x35, 0x4f);

    const string APP_NAME = "Starwork";
    const string APP_VERSION = "2.2.1";
    const string APP_PUBLISHER = "Starlight AI";
    const string APP_URL = "https://starlightapp.org/starwork";
    const string MAGIC = "STWRKPKG";

    static Window _window;
    static string _installDir;
    static bool _failed = false;
    static bool _silent = false;
    static bool _restart = true;
    static bool _background = false;
    static bool _uninstallMode = false;

    [STAThread]
    static int Main(string[] args)
    {
        foreach (var a in args)
        {
            if (a.Equals("/S", StringComparison.OrdinalIgnoreCase) ||
                a.Equals("/silent", StringComparison.OrdinalIgnoreCase))
                _silent = true;
            if (a.Equals("/norestart", StringComparison.OrdinalIgnoreCase)) _restart = false;
            if (a.Equals("/background", StringComparison.OrdinalIgnoreCase)) _background = true;
            if (a.Equals("/uninstall", StringComparison.OrdinalIgnoreCase))
                _uninstallMode = true;
        }

        _installDir = Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
            "Programs", APP_NAME);

        // Check if running as uninstaller (from install dir as uninstall.exe)
        string selfPath = Process.GetCurrentProcess().MainModule.FileName;
        string selfName = Path.GetFileName(selfPath);
        if (selfName.Equals("uninstall.exe", StringComparison.OrdinalIgnoreCase))
            _uninstallMode = true;

        if (_uninstallMode)
        {
            if (_silent)
            {
                DoUninstall();
                return 0;
            }
            return RunGui(true);
        }

        if (_silent)
        {
            // The app closes by itself, which also removes its temporary files.
            for (int i = 0; i < 100 && IsRunning(); i++) Thread.Sleep(200);
            DoInstall(null, null);
            // Relaunch after update — use explorer.exe so the app runs as standard user.
            // Also after a failure: then the version from before is still there.
            string launcherPath = Path.Combine(_installDir, _background ? "starwork-app.exe" : "starwork.exe");
            if (_restart && File.Exists(launcherPath))
                Process.Start("explorer.exe", "\"" + launcherPath + "\"");
            return _failed ? 1 : 0;
        }

        return RunGui(false);
    }

    static int RunGui(bool isUninstall)
    {
        _window = CreateWindow();
        if (isUninstall)
            ShowUninstallWelcomePage();
        else
            ShowWelcomePage();

        new Application().Run(_window);
        return 0;
    }

    //========================================================
    // WINDOW
    //========================================================
    static Window CreateWindow()
    {
        var w = new Window
        {
            Title = APP_NAME + " Setup",
            Width = 500,
            Height = 430,
            WindowStyle = WindowStyle.None,
            AllowsTransparency = true,
            Background = Brushes.Transparent,
            WindowStartupLocation = WindowStartupLocation.CenterScreen,
            ResizeMode = ResizeMode.NoResize,
        };

        var border = new Border
        {
            CornerRadius = new CornerRadius(12),
            Background = new SolidColorBrush(BG),
            BorderBrush = new SolidColorBrush(LINE),
            BorderThickness = new Thickness(1),
            Padding = new Thickness(0),
        };
        border.Effect = new DropShadowEffect
        {
            Color = Colors.Black,
            BlurRadius = 40,
            ShadowDepth = 0,
            Opacity = 0.5,
        };

        // Main grid with title bar + content area
        var grid = new Grid();
        grid.RowDefinitions.Add(new RowDefinition { Height = new GridLength(36) }); // title bar
        grid.RowDefinitions.Add(new RowDefinition { Height = new GridLength(1, GridUnitType.Star) }); // content

        // --- Title bar (drag area + close button) ---
        var titleBar = new DockPanel
        {
            LastChildFill = false,
            Background = Brushes.Transparent,
        };

        var titleText = new TextBlock
        {
            Text = "  " + APP_NAME + " Setup",
            Foreground = new SolidColorBrush(TEXT_DIM),
            FontSize = 13,
            FontFamily = new FontFamily("Segoe UI"),
            VerticalAlignment = VerticalAlignment.Center,
        };
        DockPanel.SetDock(titleText, Dock.Left);
        titleBar.Children.Add(titleText);

        var closeBtn = new Button
        {
            Content = "✕",
            Foreground = new SolidColorBrush(TEXT_DIM),
            Background = Brushes.Transparent,
            BorderThickness = new Thickness(0),
            Width = 36,
            Height = 36,
            FontSize = 12,
            Cursor = Cursors.Hand,
        };
        closeBtn.Click += (s, e) => { _window.Close(); };
        DockPanel.SetDock(closeBtn, Dock.Right);
        titleBar.Children.Add(closeBtn);

        // Drag to move
        titleBar.MouseLeftButtonDown += (s, e) => { w.DragMove(); };

        Grid.SetRow(titleBar, 0);
        grid.Children.Add(titleBar);

        // --- Content area ---
        var content = new ContentControl { Name = "ContentArea" };
        Grid.SetRow(content, 1);
        grid.Children.Add(content);

        border.Child = grid;
        w.Content = border;
        w.Tag = content; // store content control reference

        // Fade in
        w.Opacity = 0;
        w.Loaded += (s, e) =>
        {
            var fadeIn = new DoubleAnimation(0, 1, TimeSpan.FromMilliseconds(300));
            w.BeginAnimation(Window.OpacityProperty, fadeIn);
        };

        return w;
    }

    static ContentControl GetContent()
    {
        return (ContentControl)_window.Tag;
    }

    //========================================================
    // STAR LOGO
    //========================================================
    static System.Windows.Shapes.Path CreateStar(double size, double glowOpacity)
    {
        var star = new System.Windows.Shapes.Path
        {
            Data = Geometry.Parse(
                "M12 .587l3.668 7.431 8.2 1.192-5.934 5.786 1.401 8.168L12 19.771l-7.335 3.393 1.401-8.168L.132 9.21l8.2-1.192z"),
            Fill = new SolidColorBrush(ACCENT_BRIGHT),
            Width = size,
            Height = size,
            Stretch = Stretch.Uniform,
            HorizontalAlignment = HorizontalAlignment.Center,
        };
        var glow = new DropShadowEffect
        {
            Color = ACCENT_BRIGHT,
            BlurRadius = 24,
            ShadowDepth = 0,
            Opacity = glowOpacity,
        };
        star.Effect = glow;
        // Pulsing glow animation
        var anim = new DoubleAnimation(glowOpacity, glowOpacity + 0.3, TimeSpan.FromMilliseconds(1400))
        {
            AutoReverse = true,
            RepeatBehavior = RepeatBehavior.Forever,
        };
        glow.BeginAnimation(DropShadowEffect.OpacityProperty, anim);
        return star;
    }

    //========================================================
    // STYLED BUTTON
    //========================================================
    static Button CreateButton(string text, Color bg, Color fg, bool isPrimary, RoutedEventHandler onClick)
    {
        var btn = new Button
        {
            Content = text,
            Foreground = new SolidColorBrush(fg),
            Background = new SolidColorBrush(bg),
            BorderThickness = new Thickness(0),
            FontSize = 12,
            FontWeight = isPrimary ? FontWeights.SemiBold : FontWeights.Normal,
            FontFamily = new FontFamily("Segoe UI"),
            Padding = new Thickness(24, 8, 24, 8),
            Cursor = Cursors.Hand,
        };

        // Rounded corners via template
        var template = new ControlTemplate(typeof(Button));
        var borderFactory = new FrameworkElementFactory(typeof(Border));
        borderFactory.SetValue(Border.CornerRadiusProperty, new CornerRadius(8));
        borderFactory.SetValue(Border.BackgroundProperty, new TemplateBindingExtension(Button.BackgroundProperty));
        borderFactory.SetValue(Border.PaddingProperty, new TemplateBindingExtension(Button.PaddingProperty));
        var contentFactory = new FrameworkElementFactory(typeof(ContentPresenter));
        contentFactory.SetValue(ContentPresenter.HorizontalAlignmentProperty, HorizontalAlignment.Center);
        contentFactory.SetValue(ContentPresenter.VerticalAlignmentProperty, VerticalAlignment.Center);
        borderFactory.AppendChild(contentFactory);
        template.VisualTree = borderFactory;

        // Hover trigger
        var hoverTrigger = new Trigger { Property = Button.IsMouseOverProperty, Value = true };
        if (isPrimary)
            hoverTrigger.Setters.Add(new Setter(Button.BackgroundProperty, new SolidColorBrush(Color.FromRgb(0xdc, 0xea, 0xfc))));
        else
            hoverTrigger.Setters.Add(new Setter(Button.BackgroundProperty, new SolidColorBrush(Color.FromArgb(0x40, LINE.R, LINE.G, LINE.B))));
        template.Triggers.Add(hoverTrigger);

        btn.Template = template;
        btn.Click += onClick;
        return btn;
    }

    //========================================================
    // WELCOME PAGE
    //========================================================
    static void ShowWelcomePage()
    {
        var stack = new StackPanel
        {
            VerticalAlignment = VerticalAlignment.Center,
            HorizontalAlignment = HorizontalAlignment.Center,
            Margin = new Thickness(40, 0, 40, 0),
        };

        // Star logo
        stack.Children.Add(CreateStar(56, 0.4));

        // Title
        stack.Children.Add(new TextBlock
        {
            Text = "Starwork",
            Foreground = new SolidColorBrush(TEXT),
            FontSize = 28,
            FontWeight = FontWeights.SemiBold,
            FontFamily = new FontFamily("Segoe UI"),
            HorizontalAlignment = HorizontalAlignment.Center,
            Margin = new Thickness(0, 16, 0, 0),
        });

        // Subtitle
        stack.Children.Add(new TextBlock
        {
            Text = "Local agent for Starlight AI",
            Foreground = new SolidColorBrush(TEXT_DIM),
            FontSize = 12,
            FontFamily = new FontFamily("Segoe UI"),
            HorizontalAlignment = HorizontalAlignment.Center,
            Margin = new Thickness(0, 6, 0, 0),
        });

        // Version
        stack.Children.Add(new TextBlock
        {
            Text = "Version " + APP_VERSION,
            Foreground = new SolidColorBrush(ACCENT),
            FontSize = 12,
            FontFamily = new FontFamily("Segoe UI"),
            HorizontalAlignment = HorizontalAlignment.Center,
            Margin = new Thickness(0, 8, 0, 0),
        });

        // Description
        stack.Children.Add(new TextBlock
        {
            Text = "Let Starlight work with your files, run commands and use your apps. You approve what it does.",
            Foreground = new SolidColorBrush(TEXT_DIM),
            FontSize = 13,
            FontFamily = new FontFamily("Segoe UI"),
            TextWrapping = TextWrapping.Wrap,
            TextAlignment = TextAlignment.Center,
            HorizontalAlignment = HorizontalAlignment.Center,
            Margin = new Thickness(0, 20, 0, 0),
        });

        // Install button
        var installBtn = CreateButton("Install", PRIMARY, PRIMARY_INK, true, (s, e) => ShowInstallPage());
        installBtn.Width = 200;
        installBtn.Margin = new Thickness(0, 28, 0, 0);
        stack.Children.Add(installBtn);

        // Cancel link
        var cancelLink = new TextBlock
        {
            Text = "Cancel",
            Foreground = new SolidColorBrush(Color.FromRgb(0x5a, 0x6a, 0x82)),
            FontSize = 13,
            FontFamily = new FontFamily("Segoe UI"),
            HorizontalAlignment = HorizontalAlignment.Center,
            Margin = new Thickness(0, 12, 0, 0),
            Cursor = Cursors.Hand,
        };
        cancelLink.MouseLeftButtonDown += (s, e) => { _window.Close(); };
        stack.Children.Add(cancelLink);

        GetContent().Content = stack;
    }

    //========================================================
    // INSTALL PAGE
    //========================================================
    static void ShowInstallPage()
    {
        var stack = new StackPanel
        {
            VerticalAlignment = VerticalAlignment.Center,
            HorizontalAlignment = HorizontalAlignment.Center,
            Margin = new Thickness(40, 0, 40, 0),
        };

        // Star logo (smaller)
        stack.Children.Add(CreateStar(36, 0.3));

        // Title
        stack.Children.Add(new TextBlock
        {
            Text = "Installing Starwork...",
            Foreground = new SolidColorBrush(TEXT),
            FontSize = 18,
            FontWeight = FontWeights.SemiBold,
            FontFamily = new FontFamily("Segoe UI"),
            HorizontalAlignment = HorizontalAlignment.Center,
            Margin = new Thickness(0, 16, 0, 0),
        });

        // Progress bar
        var progressBg = new Border
        {
            Width = 320,
            Height = 4,
            CornerRadius = new CornerRadius(2),
            Background = new SolidColorBrush(LINE),
            Margin = new Thickness(0, 24, 0, 0),
            HorizontalAlignment = HorizontalAlignment.Center,
        };
        var progressFill = new Border
        {
            Width = 0,
            Height = 4,
            CornerRadius = new CornerRadius(2),
            Background = new SolidColorBrush(ACCENT_BRIGHT),
            HorizontalAlignment = HorizontalAlignment.Left,
        };
        progressBg.Child = progressFill;
        stack.Children.Add(progressBg);

        // Status text
        var statusText = new TextBlock
        {
            Text = "Preparing...",
            Foreground = new SolidColorBrush(TEXT_DIM),
            FontSize = 12,
            FontFamily = new FontFamily("Segoe UI"),
            HorizontalAlignment = HorizontalAlignment.Center,
            Margin = new Thickness(0, 12, 0, 0),
        };
        stack.Children.Add(statusText);

        GetContent().Content = stack;

        // Start installation on a background thread
        var worker = new Thread(() =>
        {
            DoInstall(
                (pct) =>
                {
                    _window.Dispatcher.Invoke(() =>
                    {
                        progressFill.Width = 320.0 * pct / 100.0;
                    });
                },
                (msg) =>
                {
                    _window.Dispatcher.Invoke(() =>
                    {
                        statusText.Text = msg;
                    });
                }
            );
        });
        worker.IsBackground = true;
        worker.Start();

        // Poll for completion
        var pollTimer = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(200) };
        pollTimer.Tick += (s, e) =>
        {
            if (!worker.IsAlive)
            {
                pollTimer.Stop();
                if (_failed) ShowFailedPage(); else ShowFinishPage();
            }
        };
        pollTimer.Start();
    }

    //========================================================
    // FINISH PAGE
    //========================================================
    static void ShowFailedPage()
    {
        var stack = new StackPanel
        {
            VerticalAlignment = VerticalAlignment.Center,
            Margin = new Thickness(40, 0, 40, 0),
        };
        stack.Children.Add(new TextBlock
        {
            Text = "Starwork wasn't installed",
            Foreground = new SolidColorBrush(TEXT),
            FontSize = 22,
            FontWeight = FontWeights.SemiBold,
            FontFamily = new FontFamily("Segoe UI"),
            HorizontalAlignment = HorizontalAlignment.Center,
        });
        stack.Children.Add(new TextBlock
        {
            Text = "Close Starwork if it is still open and try again. If that doesn't help, download the installer again.",
            Foreground = new SolidColorBrush(TEXT_DIM),
            FontSize = 13,
            FontFamily = new FontFamily("Segoe UI"),
            TextWrapping = TextWrapping.Wrap,
            TextAlignment = TextAlignment.Center,
            Margin = new Thickness(0, 10, 0, 0),
        });
        var retry = CreateButton("Try again", PRIMARY, PRIMARY_INK, true, (s, e) => ShowInstallPage());
        retry.Width = 200;
        retry.Margin = new Thickness(0, 24, 0, 0);
        stack.Children.Add(retry);
        GetContent().Content = stack;
    }

    static void ShowFinishPage()
    {
        var stack = new StackPanel
        {
            VerticalAlignment = VerticalAlignment.Center,
            HorizontalAlignment = HorizontalAlignment.Center,
            Margin = new Thickness(40, 0, 40, 0),
        };

        // Star logo
        stack.Children.Add(CreateStar(56, 0.4));

        // Success title
        stack.Children.Add(new TextBlock
        {
            Text = "Starwork installed",
            Foreground = new SolidColorBrush(TEXT),
            FontSize = 22,
            FontWeight = FontWeights.SemiBold,
            FontFamily = new FontFamily("Segoe UI"),
            HorizontalAlignment = HorizontalAlignment.Center,
            Margin = new Thickness(0, 16, 0, 0),
        });

        // Message
        stack.Children.Add(new TextBlock
        {
            Text = "Find it on your desktop or in the Start menu.",
            Foreground = new SolidColorBrush(TEXT_DIM),
            FontSize = 13,
            FontFamily = new FontFamily("Segoe UI"),
            TextWrapping = TextWrapping.Wrap,
            TextAlignment = TextAlignment.Center,
            HorizontalAlignment = HorizontalAlignment.Center,
            Margin = new Thickness(0, 10, 0, 0),
        });

        // Launch checkbox
        var launchCb = new CheckBox
        {
            Content = "Open Starwork now",
            Foreground = new SolidColorBrush(TEXT),
            FontSize = 13,
            FontFamily = new FontFamily("Segoe UI"),
            IsChecked = true,
            HorizontalAlignment = HorizontalAlignment.Center,
            Margin = new Thickness(0, 20, 0, 0),
        };
        stack.Children.Add(launchCb);

        // Finish button
        var finishBtn = CreateButton("Finish", PRIMARY, PRIMARY_INK, true, (s, e) =>
        {
            if (launchCb.IsChecked == true)
            {
                string launcherPath = Path.Combine(_installDir, "starwork.exe");
                if (File.Exists(launcherPath))
                    Process.Start("explorer.exe", "\"" + launcherPath + "\"");
            }
            _window.Close();
        });
        finishBtn.Width = 200;
        finishBtn.Margin = new Thickness(0, 20, 0, 0);
        stack.Children.Add(finishBtn);

        GetContent().Content = stack;
    }

    //========================================================
    // UNINSTALL WELCOME PAGE
    //========================================================
    static void ShowUninstallWelcomePage()
    {
        var stack = new StackPanel
        {
            VerticalAlignment = VerticalAlignment.Center,
            HorizontalAlignment = HorizontalAlignment.Center,
            Margin = new Thickness(40, 0, 40, 0),
        };

        // Star logo
        stack.Children.Add(CreateStar(56, 0.4));

        // Title
        stack.Children.Add(new TextBlock
        {
            Text = "Uninstall Starwork",
            Foreground = new SolidColorBrush(TEXT),
            FontSize = 22,
            FontWeight = FontWeights.SemiBold,
            FontFamily = new FontFamily("Segoe UI"),
            HorizontalAlignment = HorizontalAlignment.Center,
            Margin = new Thickness(0, 16, 0, 0),
        });

        // Message
        stack.Children.Add(new TextBlock
        {
            Text = "Are you sure you want to remove Starwork from your computer?",
            Foreground = new SolidColorBrush(TEXT_DIM),
            FontSize = 13,
            FontFamily = new FontFamily("Segoe UI"),
            TextWrapping = TextWrapping.Wrap,
            TextAlignment = TextAlignment.Center,
            HorizontalAlignment = HorizontalAlignment.Center,
            Margin = new Thickness(0, 10, 0, 0),
        });

        // Uninstall button
        var unBtn = CreateButton("Uninstall", PRIMARY, PRIMARY_INK, true, (s, e) => ShowUninstallProgressPage());
        unBtn.Width = 200;
        unBtn.Margin = new Thickness(0, 28, 0, 0);
        stack.Children.Add(unBtn);

        // Cancel link
        var cancelLink = new TextBlock
        {
            Text = "Cancel",
            Foreground = new SolidColorBrush(Color.FromRgb(0x5a, 0x6a, 0x82)),
            FontSize = 13,
            FontFamily = new FontFamily("Segoe UI"),
            HorizontalAlignment = HorizontalAlignment.Center,
            Margin = new Thickness(0, 12, 0, 0),
            Cursor = Cursors.Hand,
        };
        cancelLink.MouseLeftButtonDown += (s, e) => { _window.Close(); };
        stack.Children.Add(cancelLink);

        GetContent().Content = stack;
    }

    //========================================================
    // UNINSTALL PROGRESS PAGE
    //========================================================
    static void ShowUninstallProgressPage()
    {
        var stack = new StackPanel
        {
            VerticalAlignment = VerticalAlignment.Center,
            HorizontalAlignment = HorizontalAlignment.Center,
            Margin = new Thickness(40, 0, 40, 0),
        };

        stack.Children.Add(CreateStar(36, 0.3));

        stack.Children.Add(new TextBlock
        {
            Text = "Removing Starwork...",
            Foreground = new SolidColorBrush(TEXT),
            FontSize = 18,
            FontWeight = FontWeights.SemiBold,
            FontFamily = new FontFamily("Segoe UI"),
            HorizontalAlignment = HorizontalAlignment.Center,
            Margin = new Thickness(0, 16, 0, 0),
        });

        var statusText = new TextBlock
        {
            Text = "Removing files...",
            Foreground = new SolidColorBrush(TEXT_DIM),
            FontSize = 12,
            FontFamily = new FontFamily("Segoe UI"),
            HorizontalAlignment = HorizontalAlignment.Center,
            Margin = new Thickness(0, 12, 0, 0),
        };
        stack.Children.Add(statusText);

        GetContent().Content = stack;

        var worker = new Thread(() =>
        {
            DoUninstall();
            Thread.Sleep(500);
        });
        worker.IsBackground = true;
        worker.Start();

        var pollTimer = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(200) };
        pollTimer.Tick += (s, e) =>
        {
            if (!worker.IsAlive)
            {
                pollTimer.Stop();
                _window.Dispatcher.Invoke(() =>
                {
                    statusText.Text = "Uninstall complete!";
                    var doneTimer = new DispatcherTimer { Interval = TimeSpan.FromSeconds(1.5) };
                    doneTimer.Tick += (s2, e2) => { doneTimer.Stop(); _window.Close(); };
                    doneTimer.Start();
                });
            }
        };
        pollTimer.Start();
    }

    //========================================================
    // SELF-EXTRACTING PAYLOAD
    //========================================================
    static byte[][] ReadPayloads()
    {
        string selfPath = Process.GetCurrentProcess().MainModule.FileName;
        byte[] selfBytes = File.ReadAllBytes(selfPath);

        // Read metadata from the end of the file
        // Format: [payload1][payload2][payload3][len1(8)][len2(8)][len3(8)][magic(8)]
        int metaSize = 8 * 3 + 8; // 3 lengths + magic = 32 bytes
        if (selfBytes.Length < metaSize)
            return null;

        // Read magic
        byte[] magicBytes = new byte[8];
        Array.Copy(selfBytes, selfBytes.Length - 8, magicBytes, 0, 8);
        string magic = Encoding.ASCII.GetString(magicBytes);
        if (magic != MAGIC)
            return null;

        // Read lengths (little-endian, 8 bytes each)
        long len1 = BitConverter.ToInt64(selfBytes, selfBytes.Length - 8 - 24);
        long len2 = BitConverter.ToInt64(selfBytes, selfBytes.Length - 8 - 16);
        long len3 = BitConverter.ToInt64(selfBytes, selfBytes.Length - 8 - 8);

        long totalPayload = len1 + len2 + len3;
        long payloadStart = selfBytes.Length - metaSize - totalPayload;
        if (payloadStart < 0)
            return null;

        byte[][] payloads = new byte[3][];

        // Payload 1: starwork-app.exe
        payloads[0] = new byte[len1];
        Array.Copy(selfBytes, payloadStart, payloads[0], 0, (int)len1);

        // Payload 2: starwork.exe (launcher)
        payloads[1] = new byte[len2];
        Array.Copy(selfBytes, payloadStart + len1, payloads[1], 0, (int)len2);

        // Payload 3: star.ico
        payloads[2] = new byte[len3];
        Array.Copy(selfBytes, payloadStart + len1 + len2, payloads[2], 0, (int)len3);

        return payloads;
    }

    //========================================================
    // INSTALL LOGIC
    //========================================================
    static void DoInstall(Action<int> onProgress, Action<string> onStatus)
    {
        _failed = false;
        try
        {
            Report(onStatus, "Stopping running processes...");
            Report(onProgress, 5);
            KillProcesses();
            Thread.Sleep(300);

            Report(onStatus, "Creating install directory...");
            Report(onProgress, 10);
            Directory.CreateDirectory(_installDir);

            // Read payloads from self
            Report(onStatus, "Reading installer data...");
            Report(onProgress, 15);
            byte[][] payloads = ReadPayloads();
            if (payloads == null)
            {
                _failed = true;
                return;
            }

            // Extract starwork-app.exe
            Report(onStatus, "Copying files...");
            Report(onProgress, 20);
            string app = Path.Combine(_installDir, "starwork-app.exe"), launcher = Path.Combine(_installDir, "starwork.exe");
            // Both are written beside the old ones first, so a full disk cannot leave half a program.
            File.WriteAllBytes(app + ".new", payloads[0]);
            File.WriteAllBytes(launcher + ".new", payloads[1]);
            Report(onProgress, 60);

            // Extract starwork.exe (launcher)
            Report(onStatus, "Copying files...");
            Report(onProgress, 65);
            Swap(app);
            Swap(launcher);
            Report(onProgress, 70);

            // Extract star.ico
            Report(onStatus, "Copying files...");
            Report(onProgress, 72);
            File.WriteAllBytes(Path.Combine(_installDir, "star.ico"), payloads[2]);

            // Copy self as uninstall.exe
            Report(onStatus, "Creating uninstaller...");
            Report(onProgress, 75);
            string selfPath = Process.GetCurrentProcess().MainModule.FileName;
            string uninstaller = Path.Combine(_installDir, "uninstall.exe");
            if (!String.Equals(Path.GetFullPath(selfPath), uninstaller, StringComparison.OrdinalIgnoreCase))
                File.Copy(selfPath, uninstaller, true);
            Report(onProgress, 78);

            // Create shortcuts
            Report(onStatus, "Creating shortcuts...");
            Report(onProgress, 80);
            string launcherPath = Path.Combine(_installDir, "starwork.exe");
            string iconPath = Path.Combine(_installDir, "star.ico");

            // Desktop shortcut
            CreateShortcut(
                Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Desktop), APP_NAME + ".lnk"),
                launcherPath, iconPath);
            Report(onProgress, 85);

            // Start Menu shortcuts
            string smDir = Path.Combine(
                Environment.GetFolderPath(Environment.SpecialFolder.Programs), APP_NAME);
            Directory.CreateDirectory(smDir);
            CreateShortcut(Path.Combine(smDir, APP_NAME + ".lnk"), launcherPath, iconPath);
            CreateShortcut(Path.Combine(smDir, "Uninstall " + APP_NAME + ".lnk"),
                Path.Combine(_installDir, "uninstall.exe"), iconPath);
            Report(onProgress, 90);

            // Registry entries
            Report(onStatus, "Registering application...");
            Report(onProgress, 92);
            WriteRegistryEntries();
            Report(onProgress, 98);

            Report(onStatus, "Installation complete!");
            Report(onProgress, 100);
            Thread.Sleep(300);
        }
        catch (Exception ex)
        {
            _failed = true;
            Report(onStatus, "Error: " + ex.Message);
        }
    }

    //========================================================
    // UNINSTALL LOGIC
    //========================================================
    static void DoUninstall()
    {
        try
        {
            KillProcesses();
            Thread.Sleep(300);

            // Remove shortcuts
            string desktop = Path.Combine(
                Environment.GetFolderPath(Environment.SpecialFolder.Desktop), APP_NAME + ".lnk");
            if (File.Exists(desktop)) File.Delete(desktop);

            string smDir = Path.Combine(
                Environment.GetFolderPath(Environment.SpecialFolder.Programs), APP_NAME);
            if (Directory.Exists(smDir)) Directory.Delete(smDir, true);

            // Remove registry
            try
            {
                Registry.CurrentUser.DeleteSubKeyTree(
                    @"Software\Microsoft\Windows\CurrentVersion\Uninstall\" + APP_NAME);
            }
            catch { }

            try {
                Registry.CurrentUser.DeleteSubKeyTree(@"Software\Classes\starwork", false);
                using (var run = Registry.CurrentUser.OpenSubKey(@"Software\Microsoft\Windows\CurrentVersion\Run", true))
                    if (run != null) run.DeleteValue("Starwork", false);
                foreach (string brand in new [] { @"Google\Chrome", @"Microsoft\Edge", "Chromium" })
                    Registry.CurrentUser.DeleteSubKeyTree(@"Software\" + brand + @"\NativeMessagingHosts\org.starlightapp.starwork", false);
            } catch { }

            // Remove files (except uninstall.exe which is running)
            string[] files = Directory.GetFiles(_installDir);
            string selfPath = Process.GetCurrentProcess().MainModule.FileName;
            foreach (string f in files)
            {
                if (!string.Equals(Path.GetFullPath(f), Path.GetFullPath(selfPath), StringComparison.OrdinalIgnoreCase))
                {
                    try { File.Delete(f); } catch { }
                }
            }

            // The Starwork browser profile with its sign-ins, and downloaded updates.
            string data = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), APP_NAME);
            try { if (Directory.Exists(data)) Directory.Delete(data, true); } catch { }

            // Schedule self-deletion (delete uninstall.exe after this process exits)
            string uninstallerPath = Path.Combine(_installDir, "uninstall.exe");
            string batPath = Path.Combine(Path.GetTempPath(), "starwork_uninstall.bat");
            File.WriteAllText(batPath,
                "@echo off\r\n" +
                "timeout /t 1 /nobreak >nul\r\n" +
                "del /f /q \"" + uninstallerPath + "\"\r\n" +
                "rmdir /q \"" + _installDir + "\"\r\n" +
                "del /f /q \"%~f0\"\r\n");
            Process.Start(new ProcessStartInfo
            {
                FileName = "cmd.exe",
                Arguments = "/c \"" + batPath + "\"",
                CreateNoWindow = true,
                UseShellExecute = false,
            });
        }
        catch { }
    }

    //========================================================
    // HELPERS
    //========================================================
    static void Swap(string path)
    {
        for (int i = 0; ; i++)
        {
            try
            {
                if (File.Exists(path)) File.Replace(path + ".new", path, null);
                else File.Move(path + ".new", path);
                return;
            }
            // A virus scanner or a program that is just ending may hold the old file for a moment.
            catch (IOException) { if (i == 40) throw; }
            catch (UnauthorizedAccessException) { if (i == 40) throw; }
            Thread.Sleep(250);
        }
    }

    static bool IsRunning()
    {
        foreach (string name in new [] { "starwork", "starwork-app" })
            foreach (var p in Process.GetProcessesByName(name))
                try {
                    if (String.Equals(Path.GetDirectoryName(p.MainModule.FileName), _installDir, StringComparison.OrdinalIgnoreCase))
                        return true;
                } catch { }
        return false;
    }

    static void KillProcesses()
    {
        string[] names = { "starwork", "starwork-app", "Starwork" };
        foreach (string name in names)
        {
            try
            {
                foreach (var p in Process.GetProcessesByName(name))
                {
                    try {
                        if (String.Equals(Path.GetDirectoryName(p.MainModule.FileName), _installDir, StringComparison.OrdinalIgnoreCase)) {
                            p.Kill(); p.WaitForExit(3000);
                        }
                    } catch { }
                }
            }
            catch { }
        }
    }

    static void CreateShortcut(string linkPath, string targetPath, string iconPath)
    {
        try
        {
            // Use WScript.Shell COM to create shortcut
            Type shellType = Type.GetTypeFromProgID("WScript.Shell");
            dynamic shell = Activator.CreateInstance(shellType);
            dynamic shortcut = shell.CreateShortcut(linkPath);
            shortcut.TargetPath = targetPath;
            shortcut.WorkingDirectory = Path.GetDirectoryName(targetPath);
            if (File.Exists(iconPath))
                shortcut.IconLocation = iconPath;
            shortcut.Save();
        }
        catch { }
    }

    static void WriteRegistryEntries()
    {
        try
        {
            using (var protocol = Registry.CurrentUser.CreateSubKey(@"Software\Classes\starwork"))
            {
                protocol.SetValue("", "URL:Starwork Pairing");
                protocol.SetValue("URL Protocol", "");
                using (var command = protocol.CreateSubKey(@"shell\open\command"))
                    command.SetValue("", "\"" + Path.Combine(_installDir,"starwork.exe") + "\" --pair-link \"%1\"");
            }
            string keyPath = @"Software\Microsoft\Windows\CurrentVersion\Uninstall\" + APP_NAME;
            using (var key = Registry.CurrentUser.CreateSubKey(keyPath))
            {
                key.SetValue("DisplayName", APP_NAME);
                key.SetValue("UninstallString", Path.Combine(_installDir, "uninstall.exe"));
                key.SetValue("DisplayIcon", Path.Combine(_installDir, "star.ico"));
                key.SetValue("DisplayVersion", APP_VERSION);
                key.SetValue("Publisher", APP_PUBLISHER);
                key.SetValue("URLInfoAbout", APP_URL);
                key.SetValue("NoModify", 1, RegistryValueKind.DWord);
                key.SetValue("NoRepair", 1, RegistryValueKind.DWord);
                key.SetValue("InstallLocation", _installDir);

                // Estimate size
                try
                {
                    long size = 0;
                    foreach (string f in Directory.GetFiles(_installDir, "*", SearchOption.AllDirectories))
                        size += new FileInfo(f).Length;
                    key.SetValue("EstimatedSize", (int)(size / 1024), RegistryValueKind.DWord);
                }
                catch { }
            }
        }
        catch { }
    }

    static void Report(Action<int> action, int value)
    {
        if (action != null) action(value);
    }

    static void Report(Action<string> action, string value)
    {
        if (action != null) action(value);
    }
}
