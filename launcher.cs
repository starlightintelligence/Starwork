// Starwork Launcher — shows a branded splash screen instantly,
// launches starwork-app.exe via the shell (so Windows 11 hosts its
// console in the modern Windows Terminal style), hides the new
// terminal window while the app loads, and reveals it once Python
// signals it's ready via a named event.
//
// A WinEvent hook (EVENT_OBJECT_SHOW) catches the console window the
// instant it appears and hides it before the user sees it. This is
// event-driven, so there's no polling delay or visible flash. The
// console host (Windows Terminal) is preserved because we hide the
// window after creation rather than suppressing it.

using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Media.Animation;
using System.Windows.Media.Effects;
using System.Windows.Threading;

class Launcher
{
    // --- Win32 P/Invoke ---
    [DllImport("user32.dll")]
    static extern bool ShowWindow(IntPtr hWnd, int nCmdShow);

    [DllImport("user32.dll")]
    static extern bool SetForegroundWindow(IntPtr hWnd);

    [DllImport("user32.dll")]
    static extern bool IsWindow(IntPtr hWnd);

    [DllImport("user32.dll")]
    static extern bool IsWindowVisible(IntPtr hWnd);

    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    static extern int GetClassName(IntPtr hWnd, StringBuilder lpClassName, int nMaxCount);

    [DllImport("user32.dll")]
    static extern bool EnumWindows(EnumWindowsProc lpEnumFunc, IntPtr lParam);
    delegate bool EnumWindowsProc(IntPtr hWnd, IntPtr lParam);

    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    static extern IntPtr CreateEventW(IntPtr lpEventAttributes, bool bManualReset, bool bInitialState, string lpName);

    [DllImport("kernel32.dll", SetLastError = true)]
    static extern uint WaitForSingleObject(IntPtr hHandle, uint dwMilliseconds);

    [DllImport("kernel32.dll", SetLastError = true)]
    static extern bool CloseHandle(IntPtr hObject);

    [DllImport("kernel32.dll")]
    static extern uint GetLastError();

    [DllImport("user32.dll")]
    static extern IntPtr SetWinEventHook(uint eventMin, uint eventMax, IntPtr hmodWinEventProc, WinEventDelegate lpfnWinEventProc, uint idProcess, uint idThread, uint dwFlags);

    [DllImport("user32.dll")]
    static extern bool UnhookWinEvent(IntPtr hWinEventHook);

    const int SW_HIDE = 0;
    const int SW_SHOW = 5;
    const int SW_RESTORE = 9;
    const uint MAX_WAIT_MS = 90000; // 90s max wait for the ready signal
    const string READY_EVENT_NAME = "StarworkReady";

    const uint EVENT_OBJECT_SHOW = 0x8002;
    const uint WINEVENT_OUTOFCONTEXT = 0x0;
    const uint WINEVENT_SKIPOWNPROCESS = 0x2;

    delegate void WinEventDelegate(IntPtr hWinEventHook, uint eventType, IntPtr hwnd, int idObject, int idChild, uint dwEventThread, uint dwmsEventTime);

    static Window _splash;
    static string _logPath;
    static volatile IntPtr _consoleHwnd = IntPtr.Zero;
    static HashSet<IntPtr> _existingConsoles;
    static IntPtr _winEventHook = IntPtr.Zero;
    static volatile bool _hookActive = false;

    static void Log(string msg)
    {
        try
        {
            File.AppendAllText(_logPath,
                DateTime.Now.ToString("HH:mm:ss.fff") + " [launcher] " + msg + "\n");
        }
        catch { }
    }

    [STAThread]
    static void Main(string[] args)
    {
        _logPath = Path.Combine(Path.GetTempPath(), "starwork-launcher.log");
        try { File.WriteAllText(_logPath, "=== Starwork Launcher " + DateTime.Now.ToString() + " ===\n"); } catch { }

        Log("Launcher started. args.Length=" + args.Length);

        // Global exception handlers — log any crash
        AppDomain.CurrentDomain.UnhandledException += (s, e) =>
        {
            Log("FATAL UnhandledException: " + (e.ExceptionObject != null ? e.ExceptionObject.ToString() : "null"));
        };

        try
        {
            // Create the Application instance FIRST (required for WPF)
            var app = new Application();
            app.DispatcherUnhandledException += (s, e) =>
            {
                Log("DispatcherUnhandledException: " + e.Exception);
                e.Handled = true; // keep the app alive
            };
            app.Exit += (s, e) => Log("Application.Exit fired");
            app.SessionEnding += (s, e) => Log("Application.SessionEnding fired");
            Log("Application created");

            // Create the splash window
            _splash = CreateSplash();

            // Do all the work (find app, launch, start background thread) in the
            // Loaded event — this fires AFTER the window is shown but the message
            // loop is running, so the window stays alive.
            string[] capturedArgs = args;
            _splash.Loaded += (sender, e) =>
            {
                Log("Splash.Loaded fired — starting work");
                DoWork(capturedArgs);
            };

            // Show the splash and run the message loop.
            // Application.Run(window) shows the window and blocks until it closes.
            Log("Calling Application.Run...");
            app.Run(_splash);
            Log("Application.Run returned — launcher exiting");
        }
        catch (Exception ex)
        {
            Log("FATAL in Main: " + ex);
            try { MessageBox.Show("Launcher error: " + ex.Message, "Starwork", MessageBoxButton.OK, MessageBoxImage.Error); } catch { }
        }
    }

    static void DoWork(string[] args)
    {
        try
        {
            // Find the main app
            string dir = AppDomain.CurrentDomain.BaseDirectory;
            string appPath = Path.Combine(dir, "starwork-app.exe");
            Log("Looking for: " + appPath);

            if (!File.Exists(appPath))
            {
                string legacyPath = Path.Combine(dir, "starwork.exe");
                string selfPath = Process.GetCurrentProcess().MainModule.FileName;
                if (File.Exists(legacyPath) &&
                    !string.Equals(Path.GetFullPath(legacyPath), Path.GetFullPath(selfPath), StringComparison.OrdinalIgnoreCase))
                {
                    appPath = legacyPath;
                    Log("Using legacy path: " + appPath);
                }
                else
                {
                    Log("ERROR: starwork-app.exe not found");
                    MessageBox.Show(
                        "Could not find starwork-app.exe.\nPlease reinstall Starwork.",
                        "Starwork", MessageBoxButton.OK, MessageBoxImage.Error);
                    _splash.Close();
                    return;
                }
            }

            // Snapshot existing console/terminal windows so we only hide
            // the NEW window created for our app (never the user's existing
            // Windows Terminal windows/tabs).
            _existingConsoles = SnapshotConsoleWindows();
            Log("Existing console/terminal windows: " + _existingConsoles.Count);

            // Set up a WinEvent hook to catch the console window the instant
            // it's shown. This is event-driven (no polling delay), so the
            // window is hidden before the user ever sees it.
            _consoleHwnd = IntPtr.Zero;
            _winEventHook = SetWinEventHook(EVENT_OBJECT_SHOW, EVENT_OBJECT_SHOW,
                IntPtr.Zero, OnWindowShow, 0, 0,
                WINEVENT_OUTOFCONTEXT | WINEVENT_SKIPOWNPROCESS);
            Log("SetWinEventHook: " + _winEventHook);
            _hookActive = (_winEventHook != IntPtr.Zero);

            // Create the named event (Python will set this when ready)
            IntPtr readyEvent = CreateEventW(IntPtr.Zero, true, false, READY_EVENT_NAME);
            if (readyEvent == IntPtr.Zero)
            {
                Log("Event creation failed, error: " + GetLastError());
            }
            else
            {
                Log("CreateEventW: handle=" + readyEvent);
            }

            // Launch via the shell so Windows 11 delegates the console to
            // Windows Terminal (modern style). UseShellExecute=true is what
            // triggers the delegation.
            Process childProc = null;
            try
            {
                childProc = Process.Start(new ProcessStartInfo
                {
                    FileName = appPath,
                    Arguments = string.Join(" ", args),
                    WorkingDirectory = dir,
                    UseShellExecute = true,
                });
                Log("Launched starwork-app.exe via shell, PID: " + (childProc != null ? childProc.Id : -1));
            }
            catch (Exception ex)
            {
                Log("Shell launch failed: " + ex.Message);
                MessageBox.Show("Failed to start Starwork:\n" + ex.Message,
                    "Starwork", MessageBoxButton.OK, MessageBoxImage.Error);
                CloseEventSafe(readyEvent);
                _hookActive = false;
                if (_winEventHook != IntPtr.Zero) { UnhookWinEvent(_winEventHook); _winEventHook = IntPtr.Zero; }
                _splash.Close();
                return;
            }

            // Background thread: find & hide the new console window,
            // wait for the ready signal, then reveal the window.
            IntPtr capturedEvent = readyEvent;
            Process capturedProc = childProc;
            var waitThread = new Thread(() =>
            {
                try
                {
                    Log("Background thread started");
                    IntPtr consoleHwnd = WaitForConsoleWindow(capturedProc);

                    if (capturedEvent != IntPtr.Zero)
                    {
                        Log("Waiting for ready event...");
                        uint result = WaitForSingleObject(capturedEvent, MAX_WAIT_MS);
                        Log("WaitForSingleObject returned: " + result + " (0=signaled, 258=timeout)");
                        CloseHandle(capturedEvent);
                    }
                    else
                    {
                        // No event — just wait a fixed time for the app to load
                        Log("No event, sleeping 8s");
                        Thread.Sleep(8000);
                    }

                    // If the child died before signaling (e.g. error), don't bother showing
                    bool childAlive = true;
                    try { childAlive = capturedProc != null && !capturedProc.HasExited; }
                    catch { }

                    // Deactivate and unhook the WinEvent BEFORE revealing —
                    // otherwise SW_SHOW triggers EVENT_OBJECT_SHOW and the
                    // callback re-hides the window.
                    _hookActive = false;
                    if (_winEventHook != IntPtr.Zero)
                    {
                        try { UnhookWinEvent(_winEventHook); } catch { }
                        _winEventHook = IntPtr.Zero;
                    }

                    if (consoleHwnd != IntPtr.Zero && IsWindow(consoleHwnd) && childAlive)
                    {
                        Log("Revealing console window " + consoleHwnd);
                        ShowWindow(consoleHwnd, SW_SHOW);
                        ShowWindow(consoleHwnd, SW_RESTORE);
                        SetForegroundWindow(consoleHwnd);
                    }
                    else
                    {
                        Log("No console window to reveal (hwnd=" + consoleHwnd + ", alive=" + childAlive + ")");
                    }

                    // Close the splash on the UI thread
                    Log("Closing splash on UI thread");
                    _splash.Dispatcher.Invoke(() =>
                    {
                        try
                        {
                            var fade = new DoubleAnimation(1, 0, TimeSpan.FromMilliseconds(300));
                            fade.Completed += (s, e) => { _splash.Close(); };
                            _splash.BeginAnimation(Window.OpacityProperty, fade);
                        }
                        catch (Exception ex)
                        {
                            Log("Error during splash fade: " + ex);
                            try { _splash.Close(); } catch { }
                        }
                    });
                    Log("Background thread done");
                }
                catch (Exception ex)
                {
                    Log("Background thread exception: " + ex);
                }
            });
            waitThread.IsBackground = true;
            waitThread.Start();
        }
        catch (Exception ex)
        {
            Log("DoWork exception: " + ex);
        }
    }

    //========================================================
    // Snapshot all existing console/terminal window handles
    //========================================================
    static HashSet<IntPtr> SnapshotConsoleWindows()
    {
        var set = new HashSet<IntPtr>();
        EnumWindows((hwnd, lParam) =>
        {
            if (IsConsoleHostWindow(hwnd))
                set.Add(hwnd);
            return true;
        }, IntPtr.Zero);
        return set;
    }

    static bool IsConsoleHostWindow(IntPtr hwnd)
    {
        var sb = new StringBuilder(256);
        GetClassName(hwnd, sb, 256);
        string cls = sb.ToString();
        return cls == "CASCADIA_HOSTING_WINDOW_CLASS"   // Windows Terminal
            || cls == "ConsoleWindowClass";              // legacy conhost
    }

    //========================================================
    // Poll for a NEW console window (not in the snapshot) and hide it.
    // The window appears ~1-2s after launch (Windows Terminal startup).
    // We keep polling so we catch it as soon as it appears.
    //========================================================
    static IntPtr FindAndHideNewConsole(HashSet<IntPtr> existing, Process childProc)
    {
        IntPtr found = IntPtr.Zero;
        int pollMs = 0;
        const int maxPollMs = 30000; // 30s to find the window (Nuitka onefile extraction can be slow)

        while (pollMs < maxPollMs)
        {
            // Stop if the child already exited (nothing to hide)
            try
            {
                if (childProc != null && childProc.HasExited && pollMs > 3000)
                {
                    Log("Child exited before console found");
                    return IntPtr.Zero;
                }
            }
            catch { }

            EnumWindows((hwnd, lParam) =>
            {
                if (!IsConsoleHostWindow(hwnd)) return true;
                if (existing.Contains(hwnd)) return true; // pre-existing window
                if (!IsWindowVisible(hwnd)) return true;  // already hidden

                // New visible console window — this is ours
                found = hwnd;
                return false; // stop enumeration
            }, IntPtr.Zero);

            if (found != IntPtr.Zero)
            {
                Log("Found new console window " + found + " after " + pollMs + "ms — hiding");
                ShowWindow(found, SW_HIDE);
                Log("Hidden. visible=" + IsWindowVisible(found));
                return found;
            }

            Thread.Sleep(50);
            pollMs += 50;
        }

        Log("No new console window appeared within " + maxPollMs + "ms (may be hosted in an existing WT window)");
        return IntPtr.Zero;
    }

    //========================================================
    // WinEvent callback — fires the instant a window is shown.
    // We check if it's a new console window and hide it immediately.
    //========================================================
    static void OnWindowShow(IntPtr hWinEventHook, uint eventType, IntPtr hwnd, int idObject, int idChild, uint dwEventThread, uint dwmsEventTime)
    {
        if (!_hookActive) return;
        if (idObject != 0) return;
        if (hwnd == IntPtr.Zero) return;
        if (!IsConsoleHostWindow(hwnd)) return;
        if (_existingConsoles != null && _existingConsoles.Contains(hwnd)) return;

        ShowWindow(hwnd, SW_HIDE);
        _consoleHwnd = hwnd;
        Log("WinEvent: hid new console window " + hwnd + " (visible=" + IsWindowVisible(hwnd) + ")");
    }

    //========================================================
    // Wait for the console window to be found (via WinEvent hook
    // or polling fallback).
    //========================================================
    static IntPtr WaitForConsoleWindow(Process childProc)
    {
        if (_winEventHook != IntPtr.Zero)
        {
            int pollMs = 0;
            const int maxPollMs = 30000;

            while (pollMs < maxPollMs)
            {
                if (_consoleHwnd != IntPtr.Zero)
                {
                    Log("Console window found via WinEvent after " + pollMs + "ms");
                    return _consoleHwnd;
                }

                try
                {
                    if (childProc != null && childProc.HasExited && pollMs > 3000)
                    {
                        Log("Child exited before console found");
                        return IntPtr.Zero;
                    }
                }
                catch { }

                Thread.Sleep(50);
                pollMs += 50;
            }

            Log("No console window found via WinEvent within " + maxPollMs + "ms");
            return IntPtr.Zero;
        }

        Log("WinEvent hook not active, falling back to polling");
        return FindAndHideNewConsole(_existingConsoles, childProc);
    }

    static void CloseEventSafe(IntPtr h)
    {
        if (h != IntPtr.Zero)
        {
            try { CloseHandle(h); } catch { }
        }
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
