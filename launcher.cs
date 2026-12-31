// Starwork Launcher: shows a splash screen at once, starts starwork-app.exe
// and closes when the app says that its window is up. The app is a windowed
// program, so no console or terminal window is involved.

using System;
using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;
using System.Text.RegularExpressions;
using System.Threading;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Media.Animation;
using System.Windows.Media.Effects;
using System.Windows.Threading;

class Launcher
{
    [DllImport("user32.dll")]
    static extern bool AllowSetForegroundWindow(int processId);

    const int MAX_WAIT_MS = 90000;
    const string READY_EVENT_NAME = "StarworkReady";
    static Window _splash;

    [STAThread]
    static void Main(string[] args)
    {
        var app = new Application();
        _splash = CreateSplash();
        _splash.Loaded += (s, e) => Start(args);
        app.Run(_splash);
    }

    // Only a well-formed pairing link is passed on. Any web page can open one.
    static string Arguments(string[] args)
    {
        if (args.Length == 2 && args[0] == "--pair-link"
            && Regex.IsMatch(args[1], "\\Astarwork://pair/[a-f0-9]{16}/?\\z"))
            return "--pair-link " + args[1];
        return "";
    }

    static void Start(string[] args)
    {
        string dir = AppDomain.CurrentDomain.BaseDirectory;
        string appPath = Path.Combine(dir, "starwork-app.exe");
        if (!File.Exists(appPath))
        {
            Fail("Could not find starwork-app.exe.\nPlease reinstall Starwork.");
            return;
        }
        var ready = new EventWaitHandle(false, EventResetMode.ManualReset, READY_EVENT_NAME);
        ready.Reset();
        Process child;
        try
        {
            child = Process.Start(new ProcessStartInfo
            {
                FileName = appPath,
                Arguments = Arguments(args),
                WorkingDirectory = dir,
                UseShellExecute = false,
            });
            AllowSetForegroundWindow(-1); // The app may bring its window to the front.
        }
        catch (Exception ex)
        {
            Fail("Failed to start Starwork:\n" + ex.Message);
            return;
        }
        var wait = new Thread(() =>
        {
            for (int waited = 0; waited < MAX_WAIT_MS && !child.HasExited; waited += 100)
                if (ready.WaitOne(100)) break;
            _splash.Dispatcher.Invoke(() =>
            {
                var fade = new DoubleAnimation(1, 0, TimeSpan.FromMilliseconds(200));
                fade.Completed += (s, e) => _splash.Close();
                _splash.BeginAnimation(Window.OpacityProperty, fade);
            });
        });
        wait.IsBackground = true;
        wait.Start();
    }

    static void Fail(string text)
    {
        _splash.Topmost = false;
        MessageBox.Show(text, "Starwork", MessageBoxButton.OK, MessageBoxImage.Error);
        _splash.Close();
    }

    //========================================================
    // SPLASH WINDOW
    //========================================================
    static Window CreateSplash()
    {
        // NOTE: AllowsTransparency=true causes WPF to silently fail to
        // create the window on some systems (the Loaded event never fires
        // and no HWND is created). Using WindowStyle.None without
        // transparency works reliably. We lose rounded corners and the
        // outer drop shadow, but the splash still looks clean.
        var w = new Window
        {
            Width = 400,
            Height = 240,
            WindowStyle = WindowStyle.None,
            Background = new SolidColorBrush(Color.FromRgb(0x0d, 0x14, 0x28)),
            Topmost = true,
            WindowStartupLocation = WindowStartupLocation.CenterScreen,
            ResizeMode = ResizeMode.NoResize,
        };

        var border = new Border
        {
            BorderBrush = new SolidColorBrush(Color.FromRgb(0x27, 0x35, 0x4f)),
            BorderThickness = new Thickness(1),
        };

        var stack = new StackPanel
        {
            VerticalAlignment = VerticalAlignment.Center,
            HorizontalAlignment = HorizontalAlignment.Center,
        };

        // Star logo with pulsing glow
        var star = new System.Windows.Shapes.Path
        {
            Data = Geometry.Parse(
                "M12 .587l3.668 7.431 8.2 1.192-5.934 5.786 1.401 8.168L12 19.771l-7.335 3.393 1.401-8.168L.132 9.21l8.2-1.192z"),
            Fill = new SolidColorBrush(Color.FromRgb(0x9d, 0xb8, 0xe8)),
            Width = 44, Height = 44,
            Stretch = Stretch.Uniform,
            HorizontalAlignment = HorizontalAlignment.Center,
            Margin = new Thickness(0, 0, 0, 14),
        };
        var glow = new DropShadowEffect
        {
            Color = Color.FromRgb(0x9d, 0xb8, 0xe8),
            BlurRadius = 20,
            ShadowDepth = 0,
            Opacity = 0.4,
        };
        star.Effect = glow;
        var glowAnim = new DoubleAnimation(0.4, 0.8, TimeSpan.FromMilliseconds(1200))
        {
            AutoReverse = true,
            RepeatBehavior = RepeatBehavior.Forever,
        };
        glow.BeginAnimation(DropShadowEffect.OpacityProperty, glowAnim);
        stack.Children.Add(star);

        // Title
        stack.Children.Add(new TextBlock
        {
            Text = "Starwork",
            Foreground = new SolidColorBrush(Color.FromRgb(0xe8, 0xed, 0xf5)),
            FontSize = 24,
            FontWeight = FontWeights.SemiBold,
            FontFamily = new FontFamily("Segoe UI"),
            HorizontalAlignment = HorizontalAlignment.Center,
        });

        // Subtitle
        stack.Children.Add(new TextBlock
        {
            Text = "Local agent for Starlight AI",
            Foreground = new SolidColorBrush(Color.FromRgb(0x8f, 0xa0, 0xba)),
            FontSize = 11,
            FontFamily = new FontFamily("Segoe UI"),
            HorizontalAlignment = HorizontalAlignment.Center,
            Margin = new Thickness(0, 4, 0, 0),
        });

        // Loading indicator
        var loadingText = new TextBlock
        {
            Text = "Loading",
            Foreground = new SolidColorBrush(Color.FromRgb(0x6d, 0x8c, 0xc0)),
            FontSize = 10,
            FontFamily = new FontFamily("Segoe UI"),
            HorizontalAlignment = HorizontalAlignment.Center,
            Margin = new Thickness(0, 18, 0, 0),
        };
        stack.Children.Add(loadingText);

        var dotTimer = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(350) };
        int dotCount = 0;
        dotTimer.Tick += (s, e) =>
        {
            dotCount = (dotCount + 1) % 4;
            loadingText.Text = "Loading" + new string('.', dotCount);
        };
        dotTimer.Start();

        border.Child = stack;
        w.Content = border;

        // Fade in
        w.Opacity = 0;
        w.Loaded += (s, e) =>
        {
            var fadeIn = new DoubleAnimation(0, 1, TimeSpan.FromMilliseconds(300));
            w.BeginAnimation(Window.OpacityProperty, fadeIn);
        };

        return w;
    }
}
