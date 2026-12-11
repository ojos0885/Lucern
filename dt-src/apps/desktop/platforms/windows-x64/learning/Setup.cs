using System;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.IO;
using System.Reflection;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;

namespace DeepTutorSetup {
    internal sealed class Meter : Control {
        [System.Runtime.InteropServices.DllImport("user32.dll")]
        static extern bool SystemParametersInfo(uint action, uint param, out int enabled, uint flags);
        public static bool SystemMotion() { int enabled; return SystemParametersInfo(0x1042,0,out enabled,0) ? enabled!=0 : SystemInformation.IsMenuAnimationEnabled; }
        double shown, target;
        readonly System.Windows.Forms.Timer timer = new System.Windows.Forms.Timer { Interval=16 };
        public bool Animate = SystemMotion();
        public Meter() {
            DoubleBuffered=true; AccessibleName="安装进度";AccessibleRole=AccessibleRole.ProgressBar;
            timer.Tick+=(s,e)=>{shown+=(target-shown)*.3;if(target-shown<.002){shown=target;timer.Stop();}Invalidate();};
        }
        public void SetValue(double value,bool newStage) {
            target=Math.Max(0,Math.Min(1,value));if(newStage||!Animate||target<shown){timer.Stop();shown=target;Invalidate();}
            else if(target>shown&&!timer.Enabled)timer.Start();
            AccessibleDescription=Math.Floor(target*100)+"%";
        }
        protected override void OnPaint(PaintEventArgs e) {
            e.Graphics.SmoothingMode=SmoothingMode.AntiAlias;
            var rect=ClientRectangle;int h=Math.Min(8,rect.Height);
            using(var bg=new SolidBrush(Color.FromArgb(210,225,234)))e.Graphics.FillRectangle(bg,0,(rect.Height-h)/2,Width,h);
            using(var fill=new SolidBrush(Color.FromArgb(26,97,121)))e.Graphics.FillRectangle(fill,0,(rect.Height-h)/2,(int)Math.Round(Width*shown),h);
        }
        protected override void Dispose(bool disposing) {if(disposing)timer.Dispose();base.Dispose(disposing);}
    }
    internal sealed class SetupWindow : Form {
        static readonly Color Ink=Color.FromArgb(27,47,63), Quiet=Color.FromArgb(65,87,100), Action=Color.FromArgb(25,85,111);
        readonly Label heading=new Label(), desc=new Label(), phase=new Label(), percent=new Label(),detail=new Label(),foot=new Label();
        readonly Button primary=new Button(),secondary=new Button(),choose=new Button();
        readonly TextBox location=new TextBox(); readonly Meter meter=new Meter();
        readonly CheckBox reduce=new CheckBox();
        CancellationTokenSource cancel; bool done,busy,finalizing; string lastStage="",installed;
        static Label Caption(string text,float pt,FontStyle style,Color color) {
            return new Label{Text=text,AutoSize=true,ForeColor=color,Font=new Font("Microsoft YaHei UI",pt,style)};
        }
        static void LabelAt(Control c,Label label,int x,int y,int w,int h,float pt,FontStyle style,Color color) {
            label.SetBounds(x,y,w,h);label.Font=new Font("Microsoft YaHei UI",pt,style);label.ForeColor=color;
            label.AutoEllipsis=true;c.Controls.Add(label);
        }
        static void StyleButton(Button b,string text,bool filled) {
            b.Text=text;b.FlatStyle=FlatStyle.Flat;b.FlatAppearance.BorderSize=filled?0:1;
            b.FlatAppearance.BorderColor=Color.FromArgb(175,197,211);b.BackColor=filled?Action:Color.White;
            b.ForeColor=filled?Color.White:Ink;b.Cursor=Cursors.Hand;b.UseVisualStyleBackColor=false;
        }
        readonly bool isolated;
        public SetupWindow(string initial,bool testInstall=false) {
            isolated=testInstall||InstallEngine.IsIsolated(initial);
            AutoScaleMode=AutoScaleMode.Dpi;AutoScaleDimensions=new SizeF(96,96);Font=new Font("Microsoft YaHei UI",10);
            Text="安装 Lucern 学习版";ClientSize=new Size(690,464);FormBorderStyle=FormBorderStyle.FixedSingle;
            MaximizeBox=false;StartPosition=FormStartPosition.CenterScreen;BackColor=Color.FromArgb(247,250,252);
            Icon=System.Drawing.Icon.ExtractAssociatedIcon(Application.ExecutablePath);
            var header=new Panel{BackColor=Color.FromArgb(225,237,244)};header.SetBounds(0,0,690,64);Controls.Add(header);
            var mark=new PictureBox{Image=Icon.ToBitmap(),SizeMode=PictureBoxSizeMode.Zoom};mark.SetBounds(30,16,32,32);header.Controls.Add(mark);
            var brand=Caption("Lucern",15,FontStyle.Bold,Ink);brand.Location=new Point(73,15);header.Controls.Add(brand);
            var tag=Caption("Windows  x64",9,FontStyle.Regular,Quiet);tag.Location=new Point(552,23);header.Controls.Add(tag);
            LabelAt(this,heading,32,85,626,45,23,FontStyle.Bold,Ink);
            LabelAt(this,desc,34,140,622,46,10,FontStyle.Regular,Quiet);
            LabelAt(this,phase,34,205,480,26,11,FontStyle.Bold,Ink);
            LabelAt(this,percent,545,205,109,26,11,FontStyle.Bold,Action);percent.TextAlign=ContentAlignment.TopRight;
            location.SetBounds(34,243,516,34);location.AccessibleName="安装位置";Controls.Add(location);
            choose.SetBounds(561,239,94,35);StyleButton(choose,"更改位置",false);Controls.Add(choose);
            choose.Click+=(s,e)=>{using(var dlg=new FolderBrowserDialog{Description="选择安装位置",SelectedPath=location.Text})
                if(dlg.ShowDialog(this)==DialogResult.OK)location.Text=dlg.SelectedPath;};
            meter.SetBounds(34,242,620,19);meter.Visible=false;Controls.Add(meter);
            LabelAt(this,detail,34,280,620,36,9,FontStyle.Regular,Quiet);
            reduce.Text="减少动态效果";reduce.ForeColor=Quiet;reduce.AccessibleName=reduce.Text;reduce.SetBounds(32,331,170,28);
            reduce.Checked=!Meter.SystemMotion();reduce.CheckedChanged+=(s,e)=>meter.Animate=!reduce.Checked;Controls.Add(reduce);
            var divider=new Panel{BackColor=Color.FromArgb(213,225,232)};divider.SetBounds(0,384,690,1);Controls.Add(divider);
            LabelAt(this,foot,34,410,330,27,9,FontStyle.Regular,Quiet);foot.Text="学习版 "+Build.Version;
            primary.SetBounds(524,398,131,44);secondary.SetBounds(416,398,96,44);
            StyleButton(primary,"开始安装",true);StyleButton(secondary,"取消",false);Controls.Add(primary);Controls.Add(secondary);
            AcceptButton=primary;CancelButton=secondary;secondary.DialogResult=DialogResult.None;
            primary.Click+=async(s,e)=>{if(done){try{if(!isolated)InstallEngine.Launch(installed);Close();}catch(Exception ex){MessageBox.Show(this,ex.Message);}}else await Install();};
            secondary.Click+=(s,e)=>{if(busy){if(!finalizing)cancel.Cancel();}else Close();};
            FormClosing+=(s,e)=>{if(busy){e.Cancel=true;if(!finalizing)cancel.Cancel();}};
            heading.Text="安装 Lucern 学习版";desc.Text="在这台电脑上阅读教材、提问和继续学习。";phase.Text="安装位置";
            detail.Text="程序需要 "+(Build.Size/1073741824.0).ToString("0.00")+" GB，学习数据单独保存。";
            location.Text=initial;
            if(isolated){heading.Text="安装 Lucern 测试版";desc.Text="使用独立数据，不创建桌面入口，也不替换日常安装。";}
        }
        void UpdateProgress(ProgressInfo p) {
            bool changed=p.Stage!=lastStage;lastStage=p.Stage;
            phase.Text=p.Stage;double ratio=p.Total>0?Math.Min(1,(double)p.Done/p.Total):0;
            finalizing=p.Stage=="创建启动入口"||p.Stage=="安装完成";
            if(finalizing)secondary.Enabled=false;
            percent.Text=p.Total>0?Math.Floor(100*ratio)+"%":"";
            if(p.Total>0)meter.SetValue(ratio,changed);
            detail.Text=p.Total>0?String.Format("{0:N0} / {1:N0} MB    {2}",p.Done/1048576.0,p.Total/1048576.0,p.File):(isolated?"正在完成独立测试安装。":"正在登记桌面和开始菜单入口。");
        }
        async Task Install() {
            busy=true;finalizing=false;lastStage="";cancel=new CancellationTokenSource();
            heading.Text="正在安装";desc.Text=location.Text;primary.Visible=false;secondary.Left=559;secondary.Text="取消";secondary.Enabled=true;choose.Visible=location.Visible=false;
            meter.Visible=true;phase.Text="检查安装位置";percent.Text="";detail.Text="";string dir=location.Text;
            var progress=new Progress<ProgressInfo>(UpdateProgress);
            try {
                installed=await Task.Run(()=>Program.Run(dir,cancel.Token,progress,isolated));
                done=true;heading.Text="安装完成";desc.Text="打开客户端后，可以在设置中接入自己的模型。";
                phase.Text="Lucern 已就绪";percent.Text="100%";detail.Text=installed;primary.Text="打开客户端";secondary.Text="关闭";
                if(isolated){desc.Text="测试版已独立安装，日常入口未改变。";primary.Text="完成";}
            } catch(Exception ex) {
                bool stopped=ex is OperationCanceledException;
                heading.Text=stopped?"安装已取消":"安装未完成";desc.Text=stopped?"可以重新选择位置并开始安装。":ex.Message;
                phase.Text="安装位置";percent.Text="";meter.Visible=false;location.Visible=choose.Visible=true;
                primary.Text="重试安装";secondary.Text="关闭";detail.Text="";
            } finally {busy=false;finalizing=false;secondary.Left=416;primary.Visible=secondary.Enabled=true;cancel.Dispose();}
        }
    }
    internal static class Program {
        internal static string Run(string root,CancellationToken cancel,IProgress<ProgressInfo> progress,bool isolated=false) {
            var asm=Assembly.GetExecutingAssembly();
            using(var payload=asm.GetManifestResourceStream("DeepTutor.Payload"))
            using(var manager=asm.GetManifestResourceStream("DeepTutor.Manager"))
            using(var bytes=new MemoryStream()) {
                manager.CopyTo(bytes);
                return InstallEngine.Install(root,payload,bytes.ToArray(),Build.Sha,Build.Version,Build.Size,cancel,progress,isolated);
            }
        }
        sealed class Quiet : IProgress<ProgressInfo> {public void Report(ProgressInfo p){}}
        [STAThread] static int Main(string[] args) {
            AppContext.SetSwitch("Switch.System.IO.UseLegacyPathHandling",false);AppContext.SetSwitch("Switch.System.IO.BlockLongPaths",false);
            Application.EnableVisualStyles();Application.SetCompatibleTextRenderingDefault(false);
            bool isolated=Array.Exists(args,x=>x=="--isolated");
            int i=Array.IndexOf(args,"--dir");
            if(isolated && (i<0||i+1>=args.Length||args[i+1].StartsWith("--")))return 2;
            string root=i>=0&&i+1<args.Length?args[i+1]:InstallEngine.DefaultRoot();
            bool silent=Array.Exists(args,x=>x=="/S"||x=="--silent");
            using(var mutex=new Mutex(false,@"Local\DeepTutorLearningInstaller-"+Environment.UserName)) {
                bool acquired=false;try {
                    try{acquired=mutex.WaitOne(0);}catch(AbandonedMutexException){acquired=true;}
                    if(!acquired)throw new IOException("另一个安装任务正在运行。");
                    if(silent)Run(root,CancellationToken.None,new Quiet(),isolated);else Application.Run(new SetupWindow(root,isolated));
                    return 0;
                } catch(Exception error){if(!silent)MessageBox.Show(error.Message,InstallEngine.Name);return 1;}
                finally {if(acquired)mutex.ReleaseMutex();}
            }
        }
    }
}

