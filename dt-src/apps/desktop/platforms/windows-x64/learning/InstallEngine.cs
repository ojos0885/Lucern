using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Reflection;
using System.Security.Cryptography;
using System.Text;
using System.Threading;
using Microsoft.Win32;

namespace DeepTutorSetup {
    public sealed class ProgressInfo {
        public string Stage, File;
        public long Done, Total;
        public ProgressInfo(string stage, long done, long total, string file = "") {
            Stage = stage; Done = done; Total = total; File = file;
        }
    }

    public static class InstallEngine {
        public const string Name = "Lucern 学习版";
        public const string ProductId = "7b38152a-6a76-48c1-a34e-864ae8c2d53c";
        public const string ProductKey = @"Software\DeepTutor Learning";
        public const string RemoveKey = @"Software\Microsoft\Windows\CurrentVersion\Uninstall\DeepTutor Learning";
        const string Owner = ".deeptutor-install";
        const string Isolated = ".deeptutor-isolated";
        const string Active = "active.txt";
        const string RollbackTarget = ".previous-version";
        public const string Manager = "DeepTutor.exe";
        public const string Client = "Open DeepTutor.exe";
        public static bool IsIsolated(string root) {
            string marker=Path.Combine(root,Isolated);
            if(!File.Exists(marker))return false;
            if(File.ReadAllText(marker)!=ProductId)throw new InvalidDataException("测试安装标记无效。");
            return true;
        }
        public static string DefaultRoot() {
            using (var k = Registry.CurrentUser.OpenSubKey(ProductKey))
                return (k == null ? null : k.GetValue("InstallDir") as string) ??
                    Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Programs", "DeepTutor Learning");
        }
        static string Join(string root, string relative) {
            if (String.IsNullOrWhiteSpace(relative) || Path.IsPathRooted(relative) || relative.Contains(":") ||
                relative.Split('/', '\\').Any(x => x == ".." || x == "." || x.Length == 0)) throw new InvalidDataException("安装文件路径无效。");
            string path = Path.GetFullPath(Path.Combine(root, relative));
            if (!path.StartsWith(Path.GetFullPath(root).TrimEnd('\\')+"\\", StringComparison.OrdinalIgnoreCase))
                throw new InvalidDataException("安装文件的位置无效。");
            return path;
        }
        static void NoLink(string path) {
            for (var d = new DirectoryInfo(path); d != null; d = d.Parent)
                if (d.Exists && (d.Attributes & FileAttributes.ReparsePoint) != 0) throw new IOException("此位置使用了链接。请选择普通本地文件夹。");
        }
        static void AtomicText(string path, string value) {
            string temp = path + "." + Guid.NewGuid().ToString("N") + ".tmp";
            try {
                File.WriteAllText(temp, value, new UTF8Encoding(false));
                if (File.Exists(path)) File.Replace(temp, path, null); else File.Move(temp, path);
            } finally { if (File.Exists(temp)) File.Delete(temp); }
        }
        static string Root(string dir) {
            if (String.IsNullOrWhiteSpace(dir) || !Path.IsPathRooted(dir)) throw new IOException("请选择完整的安装路径。");
            string path=Path.GetFullPath(dir).TrimEnd('\\');
            if (path.Length <= 3 || path.StartsWith(@"\\") || String.Equals(path, Environment.GetFolderPath(Environment.SpecialFolder.UserProfile), StringComparison.OrdinalIgnoreCase))
                throw new IOException("请选择本地磁盘中的专用安装文件夹。");
            NoLink(path);
            if (Directory.Exists(path) && Directory.EnumerateFileSystemEntries(path).Any() &&
                (!File.Exists(Path.Combine(path,Owner)) || File.ReadAllText(Path.Combine(path,Owner)) != ProductId))
                throw new IOException("此文件夹已有其他文件，请选择一个空文件夹或已有的学习版安装位置。");
            return path;
        }
        static void Space(long free, long required) {
            if (free < required) throw new IOException("空间不足。此版本需要 " + (required / 1073741824.0).ToString("0.00") + " GB 可用空间，请更换安装位置后重试。");
        }
        public static void CheckSpace(long free, long required) { Space(free, required); }
        public static bool Running(string root) {
            string prefix = Path.GetFullPath(root).TrimEnd('\\') + "\\versions\\";
            return Process.GetProcessesByName(Path.GetFileNameWithoutExtension(Client)).Any(p => {
                try { return p.MainModule.FileName.StartsWith(prefix, StringComparison.OrdinalIgnoreCase); }
                catch (System.ComponentModel.Win32Exception) { return false; }
                catch (InvalidOperationException) { return false; }
                finally { p.Dispose(); }
            });
        }
        static string RegString(string key,string value) {
            using(var k=Registry.CurrentUser.OpenSubKey(key))return k==null ? null : k.GetValue(value) as string;
        }
        static void Register(string root, string version) {
            using(var k=Registry.CurrentUser.CreateSubKey(ProductKey))k.SetValue("InstallDir",root);
            using(var k=Registry.CurrentUser.CreateSubKey(RemoveKey)) {
                k.SetValue("DisplayName",Name); k.SetValue("DisplayVersion",version); k.SetValue("InstallLocation",root);
                k.SetValue("DisplayIcon",Path.Combine(root,Manager)); k.SetValue("UninstallString","\""+Path.Combine(root,Manager)+"\" --uninstall");
                k.SetValue("Publisher","Lucern 学习版"); k.SetValue("NoModify",1); k.SetValue("NoRepair",1);
            }
        }
        static string[] Shortcuts() {
            return new[] {Environment.SpecialFolder.DesktopDirectory, Environment.SpecialFolder.Programs}
                .Select(folder=>Path.Combine(Environment.GetFolderPath(folder),Name+".lnk")).ToArray();
        }
        [System.Runtime.InteropServices.ComImport, System.Runtime.InteropServices.Guid("00021401-0000-0000-C000-000000000046")]
        class ShellLink {}
        [System.Runtime.InteropServices.ComImport, System.Runtime.InteropServices.Guid("000214F9-0000-0000-C000-000000000046"),
         System.Runtime.InteropServices.InterfaceType(System.Runtime.InteropServices.ComInterfaceType.InterfaceIsIUnknown)]
        interface IShellLink {
            void GetPath([System.Runtime.InteropServices.Out,System.Runtime.InteropServices.MarshalAs(System.Runtime.InteropServices.UnmanagedType.LPWStr)] StringBuilder path,int count,IntPtr data,uint flags);
            void GetIDList(out IntPtr list); void SetIDList(IntPtr list);
            void GetDescription(IntPtr value,int count);
            void SetDescription([System.Runtime.InteropServices.MarshalAs(System.Runtime.InteropServices.UnmanagedType.LPWStr)]string value);
            void GetWorkingDirectory(IntPtr value,int count);
            void SetWorkingDirectory([System.Runtime.InteropServices.MarshalAs(System.Runtime.InteropServices.UnmanagedType.LPWStr)]string value);
            void GetArguments(IntPtr value,int count);void SetArguments([System.Runtime.InteropServices.MarshalAs(System.Runtime.InteropServices.UnmanagedType.LPWStr)]string value);
            void GetHotkey(out short key);void SetHotkey(short key);void GetShowCmd(out int show);void SetShowCmd(int show);
            void GetIconLocation(IntPtr value,int count,out int index);
            void SetIconLocation([System.Runtime.InteropServices.MarshalAs(System.Runtime.InteropServices.UnmanagedType.LPWStr)]string value,int index);
            void SetRelativePath([System.Runtime.InteropServices.MarshalAs(System.Runtime.InteropServices.UnmanagedType.LPWStr)]string value,uint reserved);
            void Resolve(IntPtr window,uint flags);
            void SetPath([System.Runtime.InteropServices.MarshalAs(System.Runtime.InteropServices.UnmanagedType.LPWStr)]string value);
        }
        static void MakeLinks(string root) {
            foreach(string file in Shortcuts()) {
                Directory.CreateDirectory(Path.GetDirectoryName(file));
                var obj=new ShellLink();
                try {
                    var link=(IShellLink)obj;link.SetPath(Path.Combine(root,Manager));link.SetWorkingDirectory(root);link.SetDescription(Name);
                    ((System.Runtime.InteropServices.ComTypes.IPersistFile)obj).Save(file,true);
                } finally {System.Runtime.InteropServices.Marshal.FinalReleaseComObject(obj);}
            }
        }
        static void ClearRegistration(string root) {
            if (!String.Equals(RegString(ProductKey,"InstallDir"),root,StringComparison.OrdinalIgnoreCase))return;
            foreach(string file in Shortcuts()) {
                if(!File.Exists(file))continue;
                var obj=new ShellLink();
                try {
                    ((System.Runtime.InteropServices.ComTypes.IPersistFile)obj).Load(file,0);
                    var target=new StringBuilder(32768);((IShellLink)obj).GetPath(target,target.Capacity,IntPtr.Zero,4);
                    if(String.Equals(target.ToString(),Path.Combine(root,Manager),StringComparison.OrdinalIgnoreCase))File.Delete(file);
                } finally {System.Runtime.InteropServices.Marshal.FinalReleaseComObject(obj);}
            }
            Registry.CurrentUser.DeleteSubKeyTree(RemoveKey,false); Registry.CurrentUser.DeleteSubKeyTree(ProductKey,false);
        }
        static void Report(IProgress<ProgressInfo> p,string stage,long done,long total,string file="") {
            p.Report(new ProgressInfo(stage,done,total,file));
        }
        public static string Install(string dir, Stream archive, byte[] manager, string expectedHash, string version,
                                     long installedBytes, CancellationToken cancel, IProgress<ProgressInfo> p, bool isolated=false) {
            if (!Environment.Is64BitOperatingSystem || !String.Equals(Environment.GetEnvironmentVariable("PROCESSOR_ARCHITECTURE"),"AMD64",StringComparison.OrdinalIgnoreCase))
                throw new PlatformNotSupportedException("此安装包适用于 Windows x64 设备。");
            string root=Root(dir); bool existingIsolated=IsIsolated(root);
            if(isolated && File.Exists(Path.Combine(root,Owner)) && !existingIsolated)
                throw new IOException("不能将正式安装位置转换为测试安装，请选择新的专用文件夹。");
            isolated=isolated||existingIsolated;
            string previous=isolated ? null : RegString(ProductKey,"InstallDir");
            if (!isolated && previous!=null && !String.Equals(previous,root,StringComparison.OrdinalIgnoreCase))
                throw new IOException("此账户已有学习版。请在原安装位置升级，或先卸载旧程序。");
            if (Running(root))throw new IOException("请在 Lucern 窗口或托盘菜单中选择“彻底关闭”，然后重试。");
            string volume=Path.GetPathRoot(root);
            Space(new DriveInfo(volume).AvailableFreeSpace, installedBytes+64L*1024*1024);
            byte[] buffer=new byte[256*1024]; int count;
            Report(p,"校验安装包",0,archive.Length);
            var tick=Stopwatch.StartNew();
            using(var hash=SHA256.Create()) {
                while((count=archive.Read(buffer,0,buffer.Length))>0) {
                    cancel.ThrowIfCancellationRequested();hash.TransformBlock(buffer,0,count,buffer,0);
                    if(tick.ElapsedMilliseconds>=80){Report(p,"校验安装包",archive.Position,archive.Length);tick.Restart();}
                }
                hash.TransformFinalBlock(new byte[0],0,0);
                if(!BitConverter.ToString(hash.Hash).Replace("-","").Equals(expectedHash,StringComparison.OrdinalIgnoreCase))
                    throw new InvalidDataException("安装包校验失败，请重新获取完整安装包。");
            }
            archive.Position=0;cancel.ThrowIfCancellationRequested();
            Directory.CreateDirectory(root);
            string mark=Path.Combine(root,Owner),versions=Path.Combine(root,"versions");
            bool fresh=!File.Exists(mark);if(fresh)AtomicText(mark,ProductId);
            if(isolated && !existingIsolated)AtomicText(Path.Combine(root,Isolated),ProductId);
            Directory.CreateDirectory(versions);NoLink(versions);
            string stage=Join(versions,".staging-"+Guid.NewGuid().ToString("N"));
            string id=version+"-"+expectedHash.Substring(0,10).ToLowerInvariant()+"-"+Guid.NewGuid().ToString("N").Substring(0,8);
            string destination=Join(versions,id);Directory.CreateDirectory(stage);
            string current=Path.Combine(root,Active);string prior=File.Exists(current)?File.ReadAllText(current):null;
            string managerPath=Path.Combine(root,Manager); byte[] oldManager=File.Exists(managerPath)?File.ReadAllBytes(managerPath):null;
            bool moved=false,registered=false,managerChanged=false,committed=false;
            try {
                var inventory=new List<string>();var seen=new HashSet<string>(StringComparer.OrdinalIgnoreCase);
                using(var zip=new ZipArchive(archive,ZipArchiveMode.Read,true)) {
                    long done=0;Report(p,"安装程序文件",0,installedBytes);
                    foreach(var entry in zip.Entries) {
                        cancel.ThrowIfCancellationRequested();
                        if(entry.FullName.EndsWith("/"))continue;
                        string file=Join(stage,entry.FullName);
                        if(!seen.Add(file))throw new InvalidDataException("安装包中存在重复路径。");
                        Directory.CreateDirectory(Path.GetDirectoryName(file));
                        using(var input=entry.Open())using(var output=new FileStream(file,FileMode.CreateNew,FileAccess.Write,FileShare.None)) {
                            while((count=input.Read(buffer,0,buffer.Length))>0) {
                                cancel.ThrowIfCancellationRequested();output.Write(buffer,0,count);done+=count;
                                if(tick.ElapsedMilliseconds>=80){Report(p,"安装程序文件",done,installedBytes,Path.GetFileName(file));tick.Restart();}
                            }
                        }
                        inventory.Add(entry.FullName);
                    }
                    if(done!=installedBytes || !File.Exists(Path.Combine(stage,Client)))throw new InvalidDataException("安装文件不完整。");
                }
                if (!String.IsNullOrWhiteSpace(prior)) {
                    // Publish the predecessor with this version before switching the active pointer.
                    File.WriteAllText(Path.Combine(stage,RollbackTarget),prior.Trim(),new UTF8Encoding(false));
                    inventory.Add(RollbackTarget);
                }
                File.WriteAllLines(Path.Combine(stage,".owned-files"),inventory,new UTF8Encoding(false));
                cancel.ThrowIfCancellationRequested();Report(p,"创建启动入口",0,0);
                Directory.Move(stage,destination);moved=true;
                string managerTemp=Path.Combine(destination,".manager-new");
                File.WriteAllBytes(managerTemp,manager);
                if(File.Exists(managerPath))File.Replace(managerTemp,managerPath,null);else File.Move(managerTemp,managerPath);
                managerChanged=true;
                if(!isolated){registered=true;Register(root,version);MakeLinks(root);}
                AtomicText(current,id);committed=true;
                var history=Directory.EnumerateDirectories(versions).Where(x=>File.Exists(Path.Combine(x,".owned-files")) && x!=destination && Path.GetFileName(x)!=prior).ToList();
                foreach(string old in history){try{RemoveVersion(old);}catch(IOException){}catch(UnauthorizedAccessException){}}
                Report(p,"安装完成",installedBytes,installedBytes);
                return root;
            } finally {
                if(!committed) {
                    if(registered && prior==null)ClearRegistration(root);
                    else if(registered && prior!=null){Register(root,prior.Split(new[]{'-'},StringSplitOptions.RemoveEmptyEntries)[0]);MakeLinks(root);}
                    if(managerChanged){if(oldManager==null)File.Delete(managerPath);else File.WriteAllBytes(managerPath,oldManager);}
                    if(moved)RemoveVersion(destination);
                    if(Directory.Exists(stage))Directory.Delete(stage,true);
                    if(!Directory.EnumerateFileSystemEntries(versions).Any())Directory.Delete(versions);
                    if(fresh && File.Exists(mark))File.Delete(mark);
                    if(fresh && isolated)File.Delete(Path.Combine(root,Isolated));
                    if(Directory.Exists(root) && !Directory.EnumerateFileSystemEntries(root).Any())Directory.Delete(root);
                }
            }
        }
        static void RemoveVersion(string folder) {
            NoLink(folder);
            string manifest=Path.Combine(folder,".owned-files");if(!File.Exists(manifest))return;
            var dirs=new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            foreach(string name in File.ReadLines(manifest)) {
                string f=Join(folder,name), parent=Path.GetDirectoryName(f);NoLink(parent);File.Delete(f);
                for(string d=parent;d!=folder;d=Path.GetDirectoryName(d))dirs.Add(d);
            }
            foreach(string d in dirs.OrderByDescending(x=>x.Length))
                if(Directory.Exists(d)&&!Directory.EnumerateFileSystemEntries(d).Any())Directory.Delete(d);
            File.Delete(manifest);
            if(!Directory.EnumerateFileSystemEntries(folder).Any())Directory.Delete(folder);
        }
        public static void Rollback(string dir) {
            string root=Root(dir);
            if (Running(root)) throw new IOException("请先从客户端或托盘彻底退出 Lucern，再回退程序版本。");
            string pointer=Path.Combine(root,Active);
            string active=File.ReadAllText(pointer).Trim();
            string versions=Path.Combine(root,"versions");
            string from=Join(versions,active);
            NoLink(from);
            string record=Path.Combine(from,RollbackTarget);
            if (!File.Exists(record)) throw new IOException("当前安装没有可回退的上一版本。");
            string prior=File.ReadAllText(record).Trim();
            string target=Join(versions,prior);
            NoLink(target);
            if (prior==active || Path.GetFileName(prior)!=prior || !File.Exists(Path.Combine(target,Client)) ||
                !File.Exists(Path.Combine(target,".owned-files")))
                throw new IOException("上一版本的程序文件不完整，请重新安装。");

            if (IsIsolated(root)) {
                AtomicText(pointer,prior);
                return;
            }
            // Existing shortcuts already address the manager in the installation root.
            string oldDisplay=RegString(RemoveKey,"DisplayVersion");
            string display=System.Text.RegularExpressions.Regex.Replace(prior,@"-[0-9a-fA-F]{10}-[0-9a-fA-F]{8}$","");
            try {
                Register(root,display);
                AtomicText(pointer,prior);
            } catch {
                if (oldDisplay!=null) Register(root,oldDisplay);
                throw;
            }
        }

        public static string Launch(string dir) {
            string root=Root(dir);string id=File.ReadAllText(Path.Combine(root,Active)).Trim();
            string folder=Join(Path.Combine(root,"versions"),id);NoLink(folder);
            string exe=Path.Combine(folder,Client);
            var start=new ProcessStartInfo(exe){WorkingDirectory=folder,UseShellExecute=false};
            if(IsIsolated(root)) {
                string data=Path.Combine(root,"user-data");NoLink(data);
                start.EnvironmentVariables["OPEN_DEEPTUTOR_TEST_HOME"]=data;
                start.EnvironmentVariables["OPEN_DEEPTUTOR_ISOLATED"]="1";
            }
            Process.Start(start);
            return folder;
        }
        public static void Uninstall(string dir) {
            string root=Root(dir);
            if(!File.Exists(Path.Combine(root,Owner)) || Running(root))throw new IOException("请从 Lucern 窗口或托盘菜单彻底关闭客户端，并检查安装位置。");
            string versions=Path.Combine(root,"versions");
            foreach(string v in Directory.EnumerateDirectories(versions))RemoveVersion(v);
            if(!Directory.EnumerateFileSystemEntries(versions).Any())Directory.Delete(versions);
            bool isolated=IsIsolated(root);
            if(!isolated)ClearRegistration(root);
            File.Delete(Path.Combine(root,Active));File.Delete(Path.Combine(root,Manager));File.Delete(Path.Combine(root,Owner));
            if(isolated)File.Delete(Path.Combine(root,Isolated));
            if(!Directory.EnumerateFileSystemEntries(root).Any())Directory.Delete(root);
        }
    }
}

