using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Reflection;
using System.Runtime.CompilerServices;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

[assembly: AssemblyTitle("语忆AI")]
[assembly: AssemblyProduct("语忆AI")]
[assembly: AssemblyDescription("语忆AI独立桌面窗口")]
[assembly: AssemblyVersion("1.1.0.0")]

internal static class DesktopLauncher
{
    internal static readonly string Root = AppDomain.CurrentDomain.BaseDirectory;
    internal static readonly string Runtime = Path.Combine(Root, "runtime", "webview2");
    internal static bool NoDialog;
    internal static int ExitCode;
    [DllImport("kernel32.dll", CharSet = CharSet.Unicode)] private static extern bool SetDllDirectory(string path);
    [DllImport("user32.dll")] private static extern bool SetProcessDPIAware();

    [STAThread]
    private static int Main(string[] args)
    {
        NoDialog = Array.IndexOf(args, "--no-dialog") >= 0;
        try
        {
            string requested = null;
            for (int i = 0; i < args.Length; i++)
            {
                if (args[i] == "--no-dialog") continue;
                if (args[i] == "--url" && i + 1 < args.Length) requested = ValidateUrl(args[++i]);
                else throw new ArgumentException("无法识别的启动参数。");
            }
            SetDllDirectory(Runtime);
            AppDomain.CurrentDomain.AssemblyResolve += delegate(object sender, ResolveEventArgs e)
            {
                string name = new AssemblyName(e.Name).Name;
                if (name != "Microsoft.Web.WebView2.Core" && name != "Microsoft.Web.WebView2.WinForms") return null;
                return Assembly.LoadFrom(Path.Combine(Runtime, name + ".dll"));
            };
            SetProcessDPIAware();
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            RunWindow(requested);
            return ExitCode;
        }
        catch (Exception error) { Fail(error); return 1; }
    }

    [MethodImpl(MethodImplOptions.NoInlining)]
    private static void RunWindow(string requested) { Application.Run(new DesktopWindow(requested)); }

    internal static string ValidateUrl(string text)
    {
        Uri url;
        if (!Uri.TryCreate(text, UriKind.Absolute, out url) || url.Scheme != "http" ||
            url.Host != "127.0.0.1" || url.Port < 7788 || url.Port > 7797 ||
            url.UserInfo.Length != 0 || url.AbsolutePath != "/" || url.Query.Length != 0)
            throw new InvalidDataException("本地界面地址无效，请重新打开软件。");
        return url.AbsoluteUri;
    }

    internal static string StartConsole()
    {
        string script = Path.Combine(Root, "launcher.py");
        if (!File.Exists(script)) throw new FileNotFoundException("请使用完整程序目录或桌面快捷方式打开软件。");
        string python = Path.Combine(Root, "runtime", "python", "python.exe");
        if (!File.Exists(python))
        {
            using (Stream stream = Assembly.GetExecutingAssembly().GetManifestResourceStream("python-path"))
                if (stream != null) using (StreamReader reader = new StreamReader(stream)) python = reader.ReadToEnd().Trim();
        }
        if (!File.Exists(python)) throw new FileNotFoundException("程序运行环境不完整，请重新安装完整版本。");
        var info = new ProcessStartInfo(python, "-X utf8 \"" + script + "\" --console-url") {
            WorkingDirectory = Root, UseShellExecute = false, CreateNoWindow = true,
            RedirectStandardOutput = true, RedirectStandardError = true,
            StandardOutputEncoding = Encoding.UTF8, StandardErrorEncoding = Encoding.UTF8 };
        using (Process process = Process.Start(info))
        {
            Task<string> output = process.StandardOutput.ReadToEndAsync();
            Task<string> errors = process.StandardError.ReadToEndAsync();
            if (!process.WaitForExit(35000))
            {
                process.Kill();
                throw new TimeoutException("本地服务启动超时，请稍后重新打开软件。");
            }
            if (process.ExitCode != 0) throw new InvalidOperationException("本地服务未能启动。" + errors.Result.Trim());
            return ValidateUrl(output.Result.Trim());
        }
    }

    internal static void Fail(Exception error)
    {
        ExitCode = 1;
        try {
            Directory.CreateDirectory(Path.Combine(Root, "data"));
            File.AppendAllText(Path.Combine(Root, "data", "desktop.log"), DateTime.UtcNow.ToString("O") + " " + error + Environment.NewLine);
        } catch { }
        if (!NoDialog) MessageBox.Show("软件未能打开：" + error.Message, "语忆AI", MessageBoxButtons.OK, MessageBoxIcon.Error);
    }
}

internal sealed class DesktopWindow : Form
{
    private readonly WebView2 view;
    private readonly Label status;
    private readonly string requested;
    private string origin;
    private bool closing;
    [DllImport("user32.dll")] private static extern bool ReleaseCapture();
    [DllImport("user32.dll")] private static extern IntPtr SendMessage(IntPtr window, int message, IntPtr wParam, IntPtr lParam);
    [StructLayout(LayoutKind.Sequential)] private struct WindowPoint { public int X, Y; }
    [StructLayout(LayoutKind.Sequential)] private struct MinMaxInfo {
        public WindowPoint Reserved, MaxSize, MaxPosition, MinTrackSize, MaxTrackSize;
    }

    protected override CreateParams CreateParams {
        get {
            var parameters = base.CreateParams;
            parameters.Style |= 0x00040000 | 0x00020000 | 0x00010000 | 0x00080000;
            return parameters;
        }
    }

    protected override void WndProc(ref Message message)
    {
        // The custom client frame owns its border; classic non-client painting is white.
        if (message.Msg == 0x0085) { message.Result = IntPtr.Zero; return; }
        if (message.Msg == 0x0086) { message.Result = new IntPtr(1); return; }
        if (message.Msg == 0x0083 && message.WParam != IntPtr.Zero) { message.Result = IntPtr.Zero; return; }
        if (message.Msg == 0x0024) {
            base.WndProc(ref message);
            var info = (MinMaxInfo)Marshal.PtrToStructure(message.LParam, typeof(MinMaxInfo));
            Screen screen = Screen.FromHandle(Handle); Rectangle work = screen.WorkingArea;
            info.MaxPosition.X = work.X - screen.Bounds.X; info.MaxPosition.Y = work.Y - screen.Bounds.Y;
            info.MaxSize.X = work.Width; info.MaxSize.Y = work.Height;
            info.MinTrackSize.X = MinimumSize.Width; info.MinTrackSize.Y = MinimumSize.Height;
            Marshal.StructureToPtr(info, message.LParam, false); return;
        }
        if (message.Msg == 0x0084 && WindowState == FormWindowState.Normal) {
            long position = message.LParam.ToInt64();
            Point point = PointToClient(new Point((short)(position & 0xffff), (short)((position >> 16) & 0xffff)));
            const int edge = 6;
            bool left = point.X < edge, right = point.X >= ClientSize.Width - edge;
            bool top = point.Y < edge, bottom = point.Y >= ClientSize.Height - edge;
            int hit = top ? (left ? 13 : right ? 14 : 12) : bottom ? (left ? 16 : right ? 17 : 15) : left ? 10 : right ? 11 : 0;
            if (hit != 0) { message.Result = new IntPtr(hit); return; }
        }
        base.WndProc(ref message);
    }

    protected override void OnResize(EventArgs e)
    {
        base.OnResize(e);
        NotifyWindowState();
    }

    private void NotifyWindowState()
    {
        if (closing || view == null || view.CoreWebView2 == null) return;
        try { view.CoreWebView2.PostWebMessageAsString(WindowState == FormWindowState.Maximized ? "yuyi:window:maximized" : "yuyi:window:normal"); }
        catch (InvalidOperationException) { }
        catch (COMException) { }
    }

    private void WindowMessage(object sender, CoreWebView2WebMessageReceivedEventArgs e)
    {
        Uri source;
        if (closing || !Uri.TryCreate(e.Source, UriKind.Absolute, out source) || source.GetLeftPart(UriPartial.Authority) != origin || source.AbsolutePath != "/" || source.Query.Length != 0) return;
        string action;
        try { action = e.TryGetWebMessageAsString(); } catch (ArgumentException) { return; } catch (COMException) { return; }
        switch (action) {
            case "yuyi:window:minimize": WindowState = FormWindowState.Minimized; break;
            case "yuyi:window:maximize": WindowState = WindowState == FormWindowState.Maximized ? FormWindowState.Normal : FormWindowState.Maximized; break;
            case "yuyi:window:close": Close(); break;
            case "yuyi:window:drag": ReleaseCapture(); SendMessage(Handle, 0x00a1, new IntPtr(2), IntPtr.Zero); break;
            case "yuyi:window:resize:n": ResizeFromEdge(12); break;
            case "yuyi:window:resize:s": ResizeFromEdge(15); break;
            case "yuyi:window:resize:w": ResizeFromEdge(10); break;
            case "yuyi:window:resize:e": ResizeFromEdge(11); break;
            case "yuyi:window:resize:nw": ResizeFromEdge(13); break;
            case "yuyi:window:resize:ne": ResizeFromEdge(14); break;
            case "yuyi:window:resize:sw": ResizeFromEdge(16); break;
            case "yuyi:window:resize:se": ResizeFromEdge(17); break;
        }
    }

    private void ResizeFromEdge(int hit)
    {
        if (WindowState != FormWindowState.Normal) return;
        ReleaseCapture();
        SendMessage(Handle, 0x00a1, new IntPtr(hit), IntPtr.Zero);
    }

    private const string WindowUiScript = @"(() => {
      if (window.top !== window) return;
      const initialize = () => {
        const header = document.querySelector('header');
        if (!header || document.getElementById('yuyiWindowControls')) return;
        const nativeDrag = __NATIVE_DRAG__;
        const style = document.createElement('style');
        style.textContent = 'header{padding-right:0;user-select:none;app-region:'+(nativeDrag?'drag':'no-drag')+'}header button,header a,header input,header select{app-region:no-drag}#yuyiWindowControls{display:flex;align-self:stretch;margin:-14px 0 -14px 4px;border-left:1px solid var(--line,#30343d);app-region:no-drag}#yuyiWindowControls button{width:44px;padding:0;border:0;background:transparent;color:inherit;display:grid;place-items:center;cursor:pointer;transition:background-color .15s ease}#yuyiWindowControls button:hover{background:#343943}#yuyiWindowControls button:last-child:hover{background:#c42b3b;color:white}#yuyiWindowControls button:active{background:#464d59}#yuyiWindowControls button:focus-visible{outline:2px solid #7dd3fc;outline-offset:-4px}#yuyiWindowControls svg{pointer-events:none}';
        document.head.appendChild(style);
        const controls = document.createElement('div'); controls.id = 'yuyiWindowControls'; controls.setAttribute('role','group'); controls.setAttribute('aria-label','窗口控制');
        const icons = {minimize:'M2 6h8',maximize:'M2 2h8v8H2z',restore:'M4 2h6v6M2 4h6v6H2z',close:'M2 2l8 8M10 2l-8 8'};
        const paint = (button,icon) => {button.innerHTML='<svg aria-hidden=""true"" width=""12"" height=""12"" viewBox=""0 0 12 12"" fill=""none"" stroke=""currentColor"" stroke-width=""1""><path d=""'+icons[icon]+'""/></svg>';};
        const post = action => window.chrome.webview.postMessage('yuyi:window:'+action);
        for (const [action,label] of [['minimize','最小化'],['maximize','最大化'],['close','关闭']]) {
          const button = document.createElement('button'); button.type='button'; button.id='yuyiWindow-'+action; button.title=label; button.setAttribute('aria-label',label); paint(button,action); button.addEventListener('click',()=>post(action)); controls.appendChild(button);
        }
        header.appendChild(controls);
        const edges = {n:'top:0;left:6px;right:6px;height:6px;cursor:ns-resize',s:'bottom:0;left:6px;right:6px;height:6px;cursor:ns-resize',w:'left:0;top:6px;bottom:6px;width:6px;cursor:ew-resize',e:'right:0;top:6px;bottom:6px;width:6px;cursor:ew-resize',nw:'top:0;left:0;width:6px;height:6px;cursor:nwse-resize',ne:'top:0;right:0;width:6px;height:6px;cursor:nesw-resize',sw:'bottom:0;left:0;width:6px;height:6px;cursor:nesw-resize',se:'bottom:0;right:0;width:6px;height:6px;cursor:nwse-resize'};
        for (const [edge,position] of Object.entries(edges)) {
          const grip=document.createElement('div');grip.className='yuyiWindowEdge';grip.dataset.edge=edge;
          grip.style.cssText='position:fixed;z-index:100;background:transparent;app-region:no-drag;'+position;
          grip.addEventListener('pointerdown',event=>{if(event.button!==0)return;event.preventDefault();post('resize:'+edge);});
          document.body.appendChild(grip);
        }
        style.textContent += '.yuyiMaximized .yuyiWindowEdge{display:none}';
        window.chrome.webview.addEventListener('message',event=>{
          if (!['yuyi:window:maximized','yuyi:window:normal'].includes(event.data)) return;
          const maximized=event.data==='yuyi:window:maximized',button=document.getElementById('yuyiWindow-maximize');
          document.body.classList.toggle('yuyiMaximized',maximized);
          button.title=maximized?'还原':'最大化'; button.setAttribute('aria-label',button.title); paint(button,maximized?'restore':'maximize');
        });
        if (!nativeDrag) {
          header.addEventListener('mousedown',event=>{if(event.button!==0||event.target.closest('button,a,input,select,textarea'))return;event.preventDefault();post(event.detail===2?'maximize':'drag');});
        }
      };
      if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',initialize,{once:true});else initialize();
    })();";

    internal DesktopWindow(string requestedUrl)
    {
        requested = requestedUrl;
        Text = "语忆AI";
        FormBorderStyle = FormBorderStyle.None;
        Padding = Padding.Empty;
        StartPosition = FormStartPosition.CenterScreen;
        ClientSize = new Size(1280, 840);
        MinimumSize = new Size(960, 680);
        BackColor = Color.FromArgb(20, 22, 26);
        Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        status = new Label { Dock = DockStyle.Fill, ForeColor = Color.FromArgb(230, 232, 236),
            TextAlign = ContentAlignment.MiddleCenter, Text = "正在打开语忆AI…", Font = new Font("Microsoft YaHei UI", 11) };
        view = new WebView2 { Dock = DockStyle.Fill, Visible = false, DefaultBackgroundColor = BackColor };
        Controls.Add(view); Controls.Add(status);
        Shown += async delegate { await OpenAsync(); };
        FormClosing += delegate { closing = true; };
        FormClosed += delegate { view.Dispose(); };
    }

    private async Task OpenAsync()
    {
        try
        {
            string url = requested ?? await Task.Run(() => DesktopLauncher.StartConsole());
            if (closing) return;
            origin = new Uri(url).GetLeftPart(UriPartial.Authority);
            bool runtimeMissing = false;
            try { CoreWebView2Environment.GetAvailableBrowserVersionString(); }
            catch (WebView2RuntimeNotFoundException) { runtimeMissing = true; }
            if (runtimeMissing)
            {
                status.Text = "正在准备界面运行组件，首次使用需要联网，请稍候…";
                await Task.Run(() => InstallRuntime());
                if (closing) return;
                CoreWebView2Environment.GetAvailableBrowserVersionString();
            }
            var environment = await CoreWebView2Environment.CreateAsync(null, Path.Combine(DesktopLauncher.Root, "data", "webview2-profile"));
            if (closing) return;
            await view.EnsureCoreWebView2Async(environment);
            if (closing) return;
            view.CoreWebView2.Settings.AreHostObjectsAllowed = false;
            view.CoreWebView2.Settings.IsWebMessageEnabled = true;
            view.CoreWebView2.WebMessageReceived += WindowMessage;
            bool nativeDrag = false;
            try { view.CoreWebView2.Settings.IsNonClientRegionSupportEnabled = true; nativeDrag = true; }
            catch (COMException) { }
            catch (NotImplementedException) { }
            await view.CoreWebView2.AddScriptToExecuteOnDocumentCreatedAsync(WindowUiScript.Replace("__NATIVE_DRAG__", nativeDrag ? "true" : "false"));
            view.CoreWebView2.NavigationStarting += delegate(object sender, CoreWebView2NavigationStartingEventArgs e) {
                Uri target;
                if (!Uri.TryCreate(e.Uri, UriKind.Absolute, out target) || target.GetLeftPart(UriPartial.Authority) != origin) e.Cancel = true;
            };
            view.CoreWebView2.NewWindowRequested += delegate(object sender, CoreWebView2NewWindowRequestedEventArgs e) {
                e.Handled = true;
                Uri target;
                if (e.IsUserInitiated && Uri.TryCreate(e.Uri, UriKind.Absolute, out target) && target.Scheme == "https")
                    Process.Start(new ProcessStartInfo(target.AbsoluteUri) { UseShellExecute = true });
            };
            view.CoreWebView2.NavigationCompleted += delegate(object sender, CoreWebView2NavigationCompletedEventArgs e) {
                if (closing) return;
                if (!e.IsSuccess) { status.Text = "界面加载失败，请关闭窗口后重新打开。"; status.Visible = true; return; }
                status.Visible = false; view.Visible = true; view.BringToFront();
                NotifyWindowState();
            };
            view.CoreWebView2.ProcessFailed += delegate {
                if (!closing) { status.Text = "界面运行组件已退出，请关闭窗口后重新打开。"; status.Visible = true; status.BringToFront(); }
            };
            view.CoreWebView2.Navigate(url);
        }
        catch (Exception error) { if (!closing) { DesktopLauncher.Fail(error); Close(); } }
    }

    private static void InstallRuntime()
    {
        string bootstrapper = Path.Combine(DesktopLauncher.Runtime, "MicrosoftEdgeWebview2Setup.exe");
        if (!File.Exists(bootstrapper)) throw new FileNotFoundException("缺少微软界面运行组件安装程序，请重新安装完整版本。");
        var info = new ProcessStartInfo(bootstrapper, "/silent /install") { UseShellExecute = false, CreateNoWindow = true };
        using (Process process = Process.Start(info)) {
            // The shared Microsoft installer owns its download/install lifecycle.
            if (!process.WaitForExit(180000)) throw new TimeoutException("界面运行组件仍在安装，请稍后重新打开软件。");
            if (process.ExitCode != 0) throw new InvalidOperationException("微软界面运行组件安装未完成，请检查网络后重试。");
        }
    }
}
