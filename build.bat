@echo off
echo Building Starwork v1.2.2...
echo.

REM --- Step 1: Install Python dependencies ---
echo [1/5] Installing Python dependencies...
pip install -r requirements.txt
pip install nuitka
echo.

REM --- Step 2: Build starwork-app.exe with Nuitka ---
echo [2/5] Building starwork-app.exe with Nuitka...
python -m nuitka --onefile ^
    --output-filename=starwork-app.exe ^
    --windows-icon-from-ico=..\star.ico ^
    --include-package=websockets ^
    --include-module=rich ^
    --include-module=psutil ^
    --include-module=pyperclip ^
    --include-module=pyautogui ^
    --include-package=PIL ^
    --include-package=cv2 ^
    --include-module=numpy ^
    --include-module=pytesseract ^
    --include-module=pygetwindow ^
    --include-module=keyboard ^
    --include-module=tkinter ^
    --include-data-dir=tesseract=tesseract ^
    --output-dir=dist ^
    --assume-yes-for-downloads ^
    main.py
echo.

REM --- Step 3: Compile C# launcher (starwork.exe) ---
echo [3/5] Compiling C# launcher...
set CSC=C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe
set WPF=C:\Windows\Microsoft.NET\Framework64\v4.0.30319\WPF
%CSC% /target:winexe /out:dist\starwork.exe /win32icon:..\star.ico ^
    /win32manifest:launcher.manifest ^
    /reference:"%WPF%\PresentationFramework.dll" ^
    /reference:"%WPF%\PresentationCore.dll" ^
    /reference:"%WPF%\WindowsBase.dll" ^
    /reference:"C:\Windows\Microsoft.NET\Framework64\v4.0.30319\System.Xaml.dll" ^
    launcher.cs
echo.

REM --- Step 4: Compile C# installer ---
echo [4/5] Compiling C# installer...
%CSC% /target:winexe /out:dist\Installer.exe /win32icon:..\star.ico ^
    /reference:"%WPF%\PresentationFramework.dll" ^
    /reference:"%WPF%\PresentationCore.dll" ^
    /reference:"%WPF%\WindowsBase.dll" ^
    /reference:"C:\Windows\Microsoft.NET\Framework64\v4.0.30319\System.Xaml.dll" ^
    /reference:"C:\Windows\Microsoft.NET\Framework64\v4.0.30319\Microsoft.CSharp.dll" ^
    installer.cs
echo.

REM --- Step 5: Package self-extracting installer ---
echo [5/5] Packaging Starwork-Setup.exe...
python build_installer.py
echo.

echo Build complete!
echo   dist\starwork-app.exe  (main app)
echo   dist\starwork.exe      (launcher with splash)
echo   Starwork-Setup.exe     (installer)
echo.
pause
