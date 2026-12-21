using System.Diagnostics;
using System.IO.Ports;
namespace InkOS.Studio;
internal static class PlatformUtil {
 public static void OpenUrl(string url){
  if(OperatingSystem.IsWindows()){
   Process.Start(new ProcessStartInfo(url){UseShellExecute=true});
   return;
  }
  var psi=new ProcessStartInfo(OperatingSystem.IsMacOS()?"open":"xdg-open"){UseShellExecute=false};
  psi.ArgumentList.Add(url);
  Process.Start(psi);
 }
 public static string[] DiscoverSerialPorts(){
  if(OperatingSystem.IsWindows())return SerialPort.GetPortNames().Distinct(StringComparer.OrdinalIgnoreCase).Order(StringComparer.OrdinalIgnoreCase).ToArray();
  var ordered=new List<string>();
  var seen=new HashSet<string>(StringComparer.Ordinal);
  void Add(IEnumerable<string> items){foreach(var p in items.Order(StringComparer.Ordinal))if(seen.Add(p))ordered.Add(p);}
  if(OperatingSystem.IsLinux()){
   if(Directory.Exists("/dev")){
    Add(Directory.EnumerateFiles("/dev","ttyACM*"));
    Add(Directory.EnumerateFiles("/dev","ttyUSB*"));
   }
   Add(SerialPort.GetPortNames());
   return [..ordered];
  }
  if(OperatingSystem.IsMacOS()){
   var all=SerialPort.GetPortNames();
   Add(all.Where(p=>p.StartsWith("/dev/cu.usbmodem",StringComparison.Ordinal)||p.StartsWith("/dev/cu.usbserial",StringComparison.Ordinal)));
   Add(all.Where(p=>p.StartsWith("/dev/cu.",StringComparison.Ordinal)));
   Add(all.Where(p=>!p.StartsWith("/dev/tty.",StringComparison.Ordinal)));
   return [..ordered];
  }
  Add(SerialPort.GetPortNames());
  return [..ordered];
 }
 public static string DefaultPort(IReadOnlyList<string> ports){
  if(OperatingSystem.IsWindows()){
   if(ports.Contains("COM9",StringComparer.OrdinalIgnoreCase))return "COM9";
   return ports.Count>0?ports[0]:"COM9";
  }
  return ports.Count>0?ports[0]:"";
 }
}
