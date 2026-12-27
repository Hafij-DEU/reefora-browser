"""A stand-in for the desktop's notifications: shows nothing, clicks at once."""
import sys
from gi.repository import Gio, GLib
X='''<node><interface name="org.freedesktop.Notifications"><method name="Notify"><arg direction="in" type="s"/><arg direction="in" type="u"/><arg direction="in" type="s"/><arg direction="in" type="s"/><arg direction="in" type="s"/><arg direction="in" type="as"/><arg direction="in" type="a{sv}"/><arg direction="in" type="i"/><arg direction="out" type="u"/></method></interface></node>'''
bus=Gio.DBusConnection.new_for_address_sync(sys.argv[1],Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT|Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION,None,None); n=[0]
def call(c,sender,path,i,m,a,inv):
    n[0]+=1; k=n[0]; print("shown:",a.unpack()[3],"|",a.unpack()[4],flush=True); inv.return_value(GLib.Variant("(u)",(k,)))
    GLib.timeout_add(400,lambda: c.emit_signal(None,path,i,"ActionInvoked",GLib.Variant("(us)",(k,"default"))) and False)
bus.register_object("/org/freedesktop/Notifications",Gio.DBusNodeInfo.new_for_xml(X).interfaces[0],call,None,None)
Gio.bus_own_name_on_connection(bus,"org.freedesktop.Notifications",0,None,None); GLib.MainLoop().run()
