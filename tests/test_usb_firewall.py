"""Validate the fixed UAC command and Windows PowerShell behavior without changing runner firewall."""
import base64
import os
from pathlib import Path
import subprocess
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from deskpanel.network.usb_firewall import RULE_SCRIPT, command_for_port
from deskpanel.network.routes import POWERSHELL_ADAPTERS, adapter_index
import json

MOCK = r"""
function Get-NetAdapter {
    @(
      [pscustomobject]@{Name='이더넷 2';Status='Up';InterfaceDescription='Remote NDIS based Internet Sharing Device';ifIndex=38;InterfaceGuid='11111111-2222-3333-4444-555555555555'},
      [pscustomobject]@{Name='Ethernet';Status='Up';InterfaceDescription='Realtek PCIe GbE';ifIndex=8;InterfaceGuid='21111111-2222-3333-4444-555555555555'},
      [pscustomobject]@{Name='Disabled';Status='Disabled';InterfaceDescription='Remote NDIS';ifIndex=9;InterfaceGuid='31111111-2222-3333-4444-555555555555'},
      [pscustomobject]@{Name='USB *';Status='Up';InterfaceDescription='Remote NDIS';ifIndex=11;InterfaceGuid='41111111-2222-3333-4444-555555555555'}
    )
}
function Get-NetIPAddress {
    [CmdletBinding()] param($InterfaceIndex,$AddressFamily)
    if ($InterfaceIndex -notin @(38,11)) { throw 'Unrelated interface queried' }
    [pscustomobject]@{IPAddress='10.157.228.70'}
}
function Get-NetFirewallRule {
    [CmdletBinding()] param($Name,$PolicyStore)
    if ($Name -ne 'DeskPanel-USB-11111111222233334444555555555555-TCP-8765') { throw 'Wrong name' }
    if ($script:mode -eq 'update') { [pscustomobject]@{Group='DeskPanel USB managed'} }
    elseif ($script:mode -eq 'conflict') { [pscustomobject]@{Group='Unrelated'} }
}
function Assert-Scope {
    param($Bound)
    if ($Bound.InterfaceAlias -ne '이더넷 2' -or $Bound.LocalPort -ne 8765 -or $Bound.Protocol -ne 'TCP' -or
        $Bound.Direction -ne 'Inbound' -or $Bound.Action -ne 'Allow' -or $Bound.Enabled -ne 'True' -or
        $Bound.RemoteAddress -ne 'LocalSubnet4' -or $Bound.EdgeTraversalPolicy -ne 'Block' -or
        $Bound.Profile.Count -ne 2 -or 'Public' -notin $Bound.Profile -or 'Private' -notin $Bound.Profile -or
        $Bound.PolicyStore -ne 'PersistentStore') { throw 'Unexpected scope' }
}
function New-NetFirewallRule {
    param($Name,$DisplayName,$Group,$PolicyStore,$Direction,$Action,$Enabled,$Protocol,$LocalPort,$Profile,$InterfaceAlias,$RemoteAddress,$EdgeTraversalPolicy)
    if ($script:mode -ne 'create' -or $Group -ne 'DeskPanel USB managed') { throw 'Unexpected create' }
    Assert-Scope $PSBoundParameters
    [Console]::WriteLine('MOCK CREATE')
}
function Set-NetFirewallRule {
    param($Name,$PolicyStore,$Direction,$Action,$Enabled,$Protocol,$LocalPort,$Profile,$InterfaceAlias,$RemoteAddress,$EdgeTraversalPolicy)
    if ($script:mode -ne 'update') { throw 'Unexpected update' }
    Assert-Scope $PSBoundParameters
    [Console]::WriteLine('MOCK UPDATE')
}
"""

def powershell(script):
    encoded=base64.b64encode(script.encode("utf-16le")).decode("ascii")
    return subprocess.run(["powershell.exe","-NoProfile","-NonInteractive","-EncodedCommand",encoded],capture_output=True,timeout=30)

class FirewallTests(unittest.TestCase):
    def test_command(self):
        outer=base64.b64decode(command_for_port(8765)).decode("utf-16le")
        self.assertIn("-Verb RunAs -Wait -PassThru",outer)
        self.assertIn("WindowsPowerShell",outer)
        inner=base64.b64decode(outer.split("-EncodedCommand','")[1].split("'")[0]).decode("utf-16le")
        self.assertEqual(inner,RULE_SCRIPT.replace("__PORT__","8765"))
        self.assertIn("InterfaceAlias=$alias",inner)
        self.assertIn("RemoteAddress='LocalSubnet4'",inner)
        self.assertNotIn("Set-NetFirewallProfile",inner)
        for port in (0,65536,"8765; whoami",True):
            with self.assertRaises(ValueError):command_for_port(port)

    @unittest.skipUnless(os.name=="nt","Windows PowerShell mock test")
    def test_windows_scope(self):
        for mode,expected in (("create","MOCK CREATE"),("update","MOCK UPDATE"),("conflict","")):
            p=powershell("$script:mode='"+mode+"'\n"+MOCK+RULE_SCRIPT.replace("__PORT__","8765"))
            self.assertEqual(p.returncode,4 if mode=="conflict" else 0,(mode,p.stdout,p.stderr))
            if expected:self.assertEqual(p.stdout.decode(errors="replace").count(expected),1,p.stdout)
        p=powershell("function Get-NetAdapter { @() }\n"+RULE_SCRIPT.replace("__PORT__","8765"))
        self.assertEqual(p.returncode,3,(p.stdout,p.stderr))

    @unittest.skipUnless(os.name=="nt","Windows PowerShell UTF-8 mock test")
    def test_windows_utf8(self):
        fake=r"""
function Get-NetIPConfiguration {
    param([switch]$All)
    [pscustomobject]@{InterfaceAlias='이더넷 2';InterfaceDescription='Remote NDIS based Internet Sharing Device';InterfaceIndex=38;IPv4Address=@([pscustomobject]@{IPAddress='10.157.228.70'});IPv4DefaultGateway=@([pscustomobject]@{NextHop='10.157.228.17'})}
}
"""
        p=powershell(fake+POWERSHELL_ADAPTERS)
        self.assertEqual(p.returncode,0,p.stderr)
        m=adapter_index(json.loads(p.stdout.decode("utf-8-sig")))
        self.assertEqual(m["10.157.228.70"]["name"],"이더넷 2")
        self.assertEqual(m["10.157.228.70"]["gateway"],["10.157.228.17"])
if __name__=="__main__":unittest.main()
