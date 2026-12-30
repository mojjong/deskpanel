using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;
using System;
using System.Drawing;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;
using System.Web.Script.Serialization;
using System.Collections.Generic;

sealed class StudioForm : Form {
  const string Origin = "https://deskpanel-studio.local";
  readonly WebView2 web = new WebView2();
  readonly bool standalone;
  readonly int ownerPid;
  [DllImport("user32.dll")] static extern bool AllowSetForegroundWindow(uint processId);
  readonly string assets, cache;
  readonly JavaScriptSerializer json = new JavaScriptSerializer { MaxJsonLength = 4000000 };
  bool ready, closing;
  FormWindowState lastNonMinimized=FormWindowState.Normal;
  StreamReader input;
  StreamWriter output;
  public StudioForm(string assets,string cache,bool standalone,Size client,Size minimumClient,bool maximized,int ownerPid) {
    this.assets=assets; this.cache=cache; this.standalone=standalone;this.ownerPid=ownerPid;
    if(!standalone){input=new StreamReader(Console.OpenStandardInput(),new UTF8Encoding(false));output=new StreamWriter(Console.OpenStandardOutput(),new UTF8Encoding(false)){AutoFlush=true};}
    try{var brand=System.Drawing.Icon.ExtractAssociatedIcon(Application.ExecutablePath);if(brand!=null)Icon=brand;}catch(System.ComponentModel.Win32Exception){}catch(ArgumentException){}
    Text=standalone?"DeskPanel Studio (WebView2 Preview)":"DeskPanel Studio";
    StartPosition=FormStartPosition.CenterScreen;
    // Tk's legacy geometry is the client area, not the outer Win32 window.
    // Work-area limits are in this process's coordinate space (DPI aware or
    // virtualized); reserve the real native caption/borders before sizing.
    var area=Screen.PrimaryScreen.WorkingArea;
    var frame=SizeFromClientSize(Size.Empty);
    int maxWidth=Math.Max(360,area.Width-frame.Width-16);
    int maxHeight=Math.Max(300,area.Height-frame.Height-16);
    var desired=new Size(Math.Min(Math.Max(client.Width,minimumClient.Width),maxWidth),
                         Math.Min(Math.Max(client.Height,minimumClient.Height),maxHeight));
    var minimum=new Size(Math.Min(minimumClient.Width,desired.Width),Math.Min(minimumClient.Height,desired.Height));
    MinimumSize=SizeFromClientSize(minimum);
    ClientSize=desired;
    if(maximized){WindowState=FormWindowState.Maximized;lastNonMinimized=WindowState;}
    Resize += (_,__)=>{if(WindowState!=FormWindowState.Minimized)lastNonMinimized=WindowState;};
    BackColor=Color.FromArgb(16,28,33);
    web.Dock=DockStyle.Fill; web.DefaultBackgroundColor=BackColor;
    Controls.Add(web);
    Shown += async (_,__)=>await Initialize();
    FormClosing += (_,e)=> {if(!standalone&&!closing){e.Cancel=true; Hide(); Emit(new {type="hidden"});}};
  }
  void Emit(object payload){if(!standalone)try{output.WriteLine(json.Serialize(payload));}catch(IOException){ExitHost();}}
  void ExitHost(){closing=true;Close();}
  bool Local(string uri) {
    Uri u;
    return Uri.TryCreate(uri,UriKind.Absolute,out u)&&u.Scheme=="https"&&u.Host=="deskpanel-studio.local"&&u.Port==443&&
      (u.AbsolutePath=="/index.html"||u.AbsolutePath=="/studio.js"||u.AbsolutePath=="/studio.css"||u.AbsolutePath=="/icons.js"||u.AbsolutePath=="/brand.png");
  }
  async Task Initialize(){
    try {
      Directory.CreateDirectory(cache);
      var env=await CoreWebView2Environment.CreateAsync(null,cache,new CoreWebView2EnvironmentOptions("--disable-sync --disable-background-networking"));
      await web.EnsureCoreWebView2Async(env);
      var core=web.CoreWebView2;
      core.Settings.IsStatusBarEnabled=false;
      core.Settings.AreDefaultContextMenusEnabled=false;
      core.Settings.AreDevToolsEnabled=false;
      core.Settings.AreBrowserAcceleratorKeysEnabled=false;
      core.Settings.IsPasswordAutosaveEnabled=false;
      core.Settings.IsGeneralAutofillEnabled=false;
      core.Settings.AreHostObjectsAllowed=false;
      core.SetVirtualHostNameToFolderMapping("deskpanel-studio.local",assets,CoreWebView2HostResourceAccessKind.Deny);
      core.NavigationStarting += (_,e)=> {if(!Local(e.Uri)||ready)e.Cancel=true;};
      core.NewWindowRequested += (_,e)=>e.Handled=true;
      core.PermissionRequested += (_,e)=>e.State=CoreWebView2PermissionState.Deny;
      core.DownloadStarting += (_,e)=>e.Cancel=true;
      core.AddWebResourceRequestedFilter("*",CoreWebView2WebResourceContext.All);
      core.WebResourceRequested += (_,e)=>{if(!Local(e.Request.Uri))e.Response=env.CreateWebResourceResponse(null,403,"Forbidden","");};
      core.ProcessFailed += (_,e)=>{Emit(new {type="failed",reason="WebView2 renderer stopped"});ExitHost();};
      core.WebMessageReceived += (_,e)=>{
        if(!Local(e.Source))return;
        try{
          var message=e.WebMessageAsJson;
          if(message.Length>3500000)return;
          var row=json.DeserializeObject(message) as Dictionary<string,object>;
          if(row==null||!row.ContainsKey("type"))return;
          string type=row["type"] as string;
          if(type=="ready"&&!ready){ready=true;Emit(new {type="ready",hwnd=Handle.ToInt64()});}
          else if(ready&&!standalone&&(type=="request"||type=="save"||type=="action"||type=="presets"||type=="preset_add"||type=="preset_save"||type=="preset_delete"||type=="backup"||type=="restore"||type=="asset_validate"||type=="actions_refresh"||type=="register_action")){if(ownerPid>0&&(type=="action"||type=="backup"||type=="restore"||type=="register_action"))AllowSetForegroundWindow((uint)ownerPid);output.WriteLine(message);}
        }catch(Exception ex){if(ex is IOException)ExitHost();}
      };
      core.Navigate(Origin+"/index.html"+(standalone?"?standalone=1":""));
      if(!standalone){
        var thread=new Thread(ReadPipe){IsBackground=true,Name="Studio private pipe"};thread.Start();
        var startup=new System.Windows.Forms.Timer{Interval=12000};
        startup.Tick += (_,e)=>{startup.Stop();startup.Dispose();if(!ready){Emit(new {type="failed",reason="Startup timed out"});ExitHost();}};startup.Start();
      }
    }catch(Exception ex){Emit(new {type="failed",reason=ex.GetType().Name});Environment.ExitCode=2;ExitHost();}
  }
  void ReadPipe(){
    try{string line;while((line=input.ReadLine())!=null){string message=line;if(message.Length>3500000)continue;
      BeginInvoke(new Action(()=>{if(closing)return;try{
        var row=json.DeserializeObject(message) as Dictionary<string,object>;if(row==null||!row.ContainsKey("type"))return;
        string type=row["type"] as string;
        if(type=="quit"){ExitHost();return;}
        if(type=="show"){Show();if(WindowState==FormWindowState.Minimized)WindowState=lastNonMinimized;Activate();return;}
        if(type=="hide"){Hide();return;}
        if(ready&&(type=="snapshot"||type=="layout"||type=="saved"||type=="error"||type=="presets"||type=="preset_page"||type=="restored"||type=="notice"||type=="image_valid"||type=="action_list"||type=="action_registered"))web.CoreWebView2.PostWebMessageAsJson(message);
      }catch(InvalidOperationException){ExitHost();}catch(ArgumentException){}}));}
    }catch(IOException){}finally{try{BeginInvoke(new Action(ExitHost));}catch(InvalidOperationException){}}
  }
  static bool ParseSize(string value,out Size size){
    size=Size.Empty;var parts=value.Split('x');int w,h;
    if(parts.Length!=2||!Int32.TryParse(parts[0],out w)||!Int32.TryParse(parts[1],out h)||w<320||h<240||w>16000||h>16000)return false;
    size=new Size(w,h);return true;
  }
  [STAThread] static void Main(string[] args){
    string assets=null,cache=null; bool standalone=false,maximized=false;int ownerPid=0;
    Size client=new Size(1440,721),minimumClient=new Size(1100,620);
    for(int i=0;i<args.Length;i++){
      switch(args[i]){case "--assets":if(++i<args.Length)assets=args[i];break;case "--cache":if(++i<args.Length)cache=args[i];break;case "--standalone":standalone=true;break;case "--client-size":if(++i>=args.Length||!ParseSize(args[i],out client)){Environment.ExitCode=2;return;}break;case "--minimum-client-size":if(++i>=args.Length||!ParseSize(args[i],out minimumClient)){Environment.ExitCode=2;return;}break;case "--maximized":maximized=true;break;case "--owner-pid":if(++i>=args.Length||!Int32.TryParse(args[i],out ownerPid)||ownerPid<1){Environment.ExitCode=2;return;}break;default:Environment.ExitCode=2;return;}
    }
    if(assets==null||cache==null||!File.Exists(Path.Combine(assets,"index.html"))){Environment.ExitCode=2;return;}

    try { CoreWebView2Environment.GetAvailableBrowserVersionString(); }
    catch(Exception) { if(standalone)MessageBox.Show("Microsoft Edge WebView2 Runtime is required for the preview.","DeskPanel Studio"); Environment.ExitCode=2;return; }
    Application.EnableVisualStyles();Application.SetCompatibleTextRenderingDefault(false);
    using(var form=new StudioForm(Path.GetFullPath(assets),Path.GetFullPath(cache),standalone,client,minimumClient,maximized,ownerPid)){Application.Run(form);}
  }
}