using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Threading;
using System.Windows.Forms;

namespace DeepTutorSetup {
    internal static class ManagerProgram {
        static void WithInstallerLock(Action action) {
            using (var mutex=new Mutex(false,@"Local\DeepTutorLearningInstaller-"+Environment.UserName)) {
                bool acquired=false;
                try {
                    try { acquired=mutex.WaitOne(0); } catch (AbandonedMutexException) { acquired=true; }
                    if (!acquired) throw new IOException("安装任务正在运行，请稍后再试。");
                    action();
                } finally { if (acquired) mutex.ReleaseMutex(); }
            }
        }
        [STAThread] static int Main(string[] args) {
            AppContext.SetSwitch("Switch.System.IO.UseLegacyPathHandling",false);
            AppContext.SetSwitch("Switch.System.IO.BlockLongPaths",false);
            string self=Assembly.GetExecutingAssembly().Location;
            string root=Path.GetDirectoryName(self);
            bool silent=Array.IndexOf(args,"--silent")>=0;
            try {
                if(args.Length>=3&&args[0]=="--remove") {
                    root=Path.GetFullPath(args[1]);int pid=Int32.Parse(args[2]);
                    try{using(var parent=Process.GetProcessById(pid))parent.WaitForExit(10000);}catch(ArgumentException){}
                    WithInstallerLock(()=>InstallEngine.Uninstall(root));
                } else if(Array.IndexOf(args,"--rollback")>=0) {
                    if (!silent && MessageBox.Show("回到上一次安装的程序版本？教材、学习记录与设置会继续使用当前数据。",
                        InstallEngine.Name,MessageBoxButtons.OKCancel,MessageBoxIcon.Question)!=DialogResult.OK) return 0;
                    WithInstallerLock(()=>InstallEngine.Rollback(root));
                    if (!silent) MessageBox.Show("已回退。可以从原来的入口打开 Lucern。",InstallEngine.Name);
                } else if(Array.IndexOf(args,"--uninstall")>=0) {
                    if(!silent && MessageBox.Show("卸载 Lucern 学习版程序？教材、配置和学习记录将保留。",InstallEngine.Name,
                        MessageBoxButtons.OKCancel,MessageBoxIcon.Question)!=DialogResult.OK)return 0;
                    string tool=Path.Combine(Path.GetTempPath(),"DeepTutor-Uninstall-"+Guid.NewGuid().ToString("N")+".exe");
                    File.Copy(self,tool);
                    Process.Start(new ProcessStartInfo(tool,"--remove \""+root+"\" "+Process.GetCurrentProcess().Id+(silent?" --silent":"")){UseShellExecute=false});
                } else InstallEngine.Launch(root);
                return 0;
            } catch(Exception ex){if(!silent)MessageBox.Show(ex.Message,InstallEngine.Name);return 1;}
        }
    }
}

