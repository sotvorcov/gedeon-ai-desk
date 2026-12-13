// Public installer. Compile with build.py and the .NET Framework compiler.
using System;
using System.IO;
using System.Diagnostics;
using System.Reflection;
using System.IO.Compression;
using Microsoft.Win32;

class Setup {
    static string local=Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
    static string dest=Path.Combine(local,"Programs","GedeonAiDesk","1.2");
    static bool ru=System.Globalization.CultureInfo.CurrentUICulture.TwoLetterISOLanguageName=="ru";
    static string T(string r,string e){return ru?r:e;}
    static string Q(string value){return "\""+value+"\"";}
    static void Run(string program,string args) {
        var p=new ProcessStartInfo(program,args);
        p.WorkingDirectory=dest;
        p.UseShellExecute=false;
        using(var proc=Process.Start(p)){
            proc.WaitForExit();
            if(proc.ExitCode!=0)throw new Exception(Path.GetFileName(program)+" ("+proc.ExitCode+")");
        }
    }
    static string Python(){
        foreach(string key in new string[]{"HKEY_CURRENT_USER","HKEY_LOCAL_MACHINE"}){
            string d=Registry.GetValue(key+@"\Software\Python\PythonCore\3.12\InstallPath","","") as string;
            if(string.IsNullOrEmpty(d))continue;
            string p=Path.Combine(d,"python.exe");
            if(File.Exists(p))return p;
        }
        return null;
    }
    static void Shortcut(string file){
        dynamic shell=Activator.CreateInstance(Type.GetTypeFromProgID("WScript.Shell"));
        dynamic link=shell.CreateShortcut(file);
        link.TargetPath=Path.Combine(dest,@".venv\Scripts\pythonw.exe");
        link.Arguments=Q(Path.Combine(dest,"panel.py"));
        link.WorkingDirectory=dest;
        link.Save();
    }
    static void Install(bool test) {
        if(!Environment.Is64BitOperatingSystem)throw new Exception("Windows x64 required");
        Directory.CreateDirectory(dest);
        string py=Python();
        if(py==null){
            if(test)throw new Exception("Test requires Python 3.12");
            Console.WriteLine(T("Установка Python через WinGet","Installing Python via WinGet"));
            Run(Path.Combine(local,@"Microsoft\WindowsApps\winget.exe"),"install --exact --id Python.Python.3.12 --source winget --scope user --architecture x64");
            py=Python();
            if(py==null)throw new Exception("Install Python 3.12 x64 from python.org");
        }
        Run(py,"-I -c \"import sys,tkinter,ensurepip,venv;sys.exit(0 if sys.maxsize>2**32 and sys.version_info[:2]==(3,12) else 1)\"");
        using(var stream=Assembly.GetExecutingAssembly().GetManifestResourceStream("desk.zip"))
        using(var z=new ZipArchive(stream,ZipArchiveMode.Read)){
            foreach(var e in z.Entries){
                if(e.FullName!="Windows/"+e.Name||e.Name.Contains("\\")||e.Name.Contains(":"))throw new InvalidDataException();
                e.ExtractToFile(Path.Combine(dest,e.Name),true);
            }
        }
        Console.WriteLine(T("Подготовка окружения и загрузка библиотек из PyPI…","Creating environment and installing packages from PyPI…"));
        string v=Path.Combine(dest,@".venv\Scripts\python.exe");
        Run(py,"-I -m venv .venv");
        Run(v,"-I -m pip --isolated install --disable-pip-version-check -r requirements.txt");
        Run(v,"-c \"import tkinter,desk,digest,qrcode;from PIL import ImageTk\"");
        Shortcut(Path.Combine(test?dest:Environment.GetFolderPath(Environment.SpecialFolder.Programs),"Gedeon Ai Desk 1.2.lnk"));
    }
    [STAThread] static int Main(string[] args){
        bool test=args.Length==1&&args[0]=="--test";
        if(test)dest=Path.Combine(Environment.CurrentDirectory,"Desk-test-"+Guid.NewGuid().ToString("N"));
        try{
            Console.OutputEncoding=System.Text.Encoding.UTF8;
            Console.WriteLine("GEDEON AI DESK   /   1.2   /   WINDOWS x64\n");
            if(!test){
                Console.WriteLine("1  Русский    2  English");
                ru=Console.ReadLine()!="2";
                Console.WriteLine(T("Установим программу и ярлык в меню «Пуск». Нужен интернет. При необходимости WinGet установит Python 3.12 для текущего пользователя. Библиотеки будут загружены из PyPI. Голос и расписание подключаются отдельно.","This installs Desk and a Start menu shortcut. Internet required. WinGet installs Python 3.12 for your user if missing. Dependencies come from PyPI. Voice and scheduling are optional."));
                Console.WriteLine(dest);
                Console.WriteLine(T("Введите 1 и нажмите Enter для установки. Enter без цифры отменяет установку.","Enter 1 to install or press Enter alone to cancel."));
                if(Console.ReadLine()!="1")return 0;
            }
            Install(test);
            Console.WriteLine(T("Готово. Пуск → Gedeon Ai Desk 1.2 → Вход.","Ready. Start → Gedeon Ai Desk 1.2 → Sign in."));
            return 0;
        }catch(Exception e){
            Console.WriteLine(e.Message);
            Console.WriteLine(T("Проверьте интернет, WinGet и Python 3.12 x64 с Tk и pip. Ручная установка описана в 00-START.txt.","Check your connection, WinGet and Python 3.12 x64 with Tk and pip. See README.en.md for manual setup."));
            return 1;
        }finally{if(!test){Console.WriteLine("Enter");Console.ReadLine();}}
    }
}
