using System;
using System.IO;
using System.IO.Compression;
using System.Security.Cryptography;
using System.Text;
using System.Threading;
using Microsoft.Win32;
using DeepTutorSetup;

class InstallEngineTests {
    class Quiet : IProgress<ProgressInfo> { public void Report(ProgressInfo p) {} }
    static void Check(bool value,string why) { if(!value)throw new Exception(why); }
    static string Hash(byte[] bytes) { using(var h=SHA256.Create())return BitConverter.ToString(h.ComputeHash(bytes)).Replace("-",""); }
    static byte[] Zip(string name) {
        using(var stream=new MemoryStream()) {
            using(var z=new ZipArchive(stream,ZipArchiveMode.Create,true))
                using(var w=new StreamWriter(z.CreateEntry(name).Open(),new UTF8Encoding(false)))w.Write("client");
            return stream.ToArray();
        }
    }
    static void Install(string root,byte[] zip,string version,bool isolated,CancellationToken token) {
        using(var stream=new MemoryStream(zip))InstallEngine.Install(root,stream,new byte[]{1,2,3},Hash(zip),version,6,token,new Quiet(),isolated);
    }
    static void Fails(Action action,string name) { bool failed=false;try{action();}catch(IOException){failed=true;}catch(System.IO.InvalidDataException){failed=true;}catch(OperationCanceledException){failed=true;} Check(failed,name); }
    static string Registration() {
        var b=new StringBuilder();
        foreach(var key in new[]{InstallEngine.ProductKey,InstallEngine.RemoveKey})
            using(var k=Registry.CurrentUser.OpenSubKey(key)) {
                b.Append(key+":");if(k==null){b.Append("absent;");continue;}
                var names=k.GetValueNames();Array.Sort(names);foreach(var n in names)b.Append(n+"="+k.GetValue(n)+";");
            }
        foreach(var folder in new[]{Environment.SpecialFolder.DesktopDirectory,Environment.SpecialFolder.Programs}) {
            var file=Path.Combine(Environment.GetFolderPath(folder),InstallEngine.Name+".lnk");
            b.Append(File.Exists(file)?Hash(File.ReadAllBytes(file)):"absent");
        }
        return b.ToString();
    }
    static int Main(string[] args) {
        try { return Run(args); }
        catch(Exception ex) { Console.Error.WriteLine(ex.GetType().FullName);Console.Error.WriteLine(ex.Message);return 1; }
    }
    static int Run(string[] args) {
        string parent=Path.GetFullPath(args[0]),before=Registration();
        Check(!Directory.Exists(parent),"use a new disposable test folder");Directory.CreateDirectory(parent);
        var zip=Zip(InstallEngine.Client);string root=Path.Combine(parent,"isolated");
        Install(root,zip,"r54-a",true,CancellationToken.None);
        Check(InstallEngine.IsIsolated(root),"isolated marker");
        string active=File.ReadAllText(Path.Combine(root,"active.txt"));
        Directory.CreateDirectory(Path.Combine(root,"user-data"));File.WriteAllText(Path.Combine(root,"user-data","keep.json"),"retained");
        Install(root,zip,"r54-b",false,CancellationToken.None);
        Check(InstallEngine.IsIsolated(root),"upgrade retains isolation without flag");
        Check(File.ReadAllText(Path.Combine(root,"active.txt"))!=active,"new version activated");
        Check(File.Exists(Path.Combine(root,"versions",active,InstallEngine.Client)),"previous version retained");
        Check(before==Registration(),"isolated install or upgrade changed registration/shortcuts");
        InstallEngine.Rollback(root);
        Check(File.ReadAllText(Path.Combine(root,"active.txt"))==active,"previous program selected");
        Check(File.ReadAllText(Path.Combine(root,"user-data","keep.json"))=="retained","rollback preserves user data");
        Fails(()=>InstallEngine.Rollback(root),"original install has no predecessor");
        Check(before==Registration(),"isolated rollback changed registration/shortcuts");
        var cancelled=new CancellationTokenSource();cancelled.Cancel();
        Fails(()=>Install(Path.Combine(parent,"cancel"),zip,"cancel",true,cancelled.Token),"cancelled install");
        Fails(()=>Install(Path.Combine(parent,"escape"),Zip("../escape.txt"),"bad",true,CancellationToken.None),"archive path escape");
        Check(!File.Exists(Path.Combine(parent,"escape.txt")),"no path escape");
        string formal=Path.Combine(parent,"existing-formal");Directory.CreateDirectory(formal);
        File.WriteAllText(Path.Combine(formal,".deeptutor-install"),InstallEngine.ProductId);
        Fails(()=>Install(formal,zip,"convert",true,CancellationToken.None),"refuse conversion of formal install");
        InstallEngine.Uninstall(root);
        Check(!File.Exists(Path.Combine(root,"DeepTutor.exe")),"program uninstalled");
        Check(File.ReadAllText(Path.Combine(root,"user-data","keep.json"))=="retained","data preserved");
        Check(before==Registration(),"isolated uninstall changed registration/shortcuts");
        Console.WriteLine("PASS: install, upgrade, cancellation, traversal, conversion guard, data and registration preservation");return 0;
    }
}

