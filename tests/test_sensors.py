"""No driver install on the test machine; exercise parser, eligibility, fallback and integrity."""
import sys
from pathlib import Path
import unittest
import tempfile
import os
import time
from unittest.mock import patch, MagicMock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import deskpanel.monitoring.sensors as s
import deskpanel.monitoring.sensor_bridge as bridge
import deskpanel.agent as agent

class SensorTests(unittest.TestCase):
    def test_parsing(self):
        self.assertEqual(s.parse_reading('{"temp_c":62.5,"label":"CPU Package","status":"ok"}'), (62.5,"CPU Package","ok"))
        for val in ("null", "true", "0", "121", "NaN", '"50"'):
            self.assertIsNone(s.parse_reading('{"temp_c":'+val+',"status":"ok"}'))
        self.assertEqual(s.parse_reading('{"temp_c":null,"status":"driver_missing"}'),(None,None,"driver_missing"))
        self.assertIsNone(s.parse_reading('[]'))
    def test_driver_prompt(self):
        self.assertTrue(s.needs_driver("driver_missing","wmi",False))
        self.assertTrue(s.needs_driver("driver_missing","unavailable",False))
        for status, source, installed in [("driver_missing","lhm",False),("driver_missing","embedded_lhm",False),
            ("unavailable","unavailable",False),("waiting","unavailable",False),
            ("driver_missing","unavailable",True),("driver_missing","unavailable",None)]:
            self.assertFalse(s.needs_driver(status,source,installed))
    def test_fallback(self):
        import threading
        sampler=agent.Sampler(threading.Event())
        with patch.object(sampler.sensor_reader,"read",return_value=(67,"CPU Package","ok")), \
             patch.object(agent,"read_lhm_cpu_temp") as lhm:
            self.assertEqual(sampler.read_cpu_temp(),(67,"embedded_lhm","CPU Package"))
            lhm.assert_not_called()
        with patch.object(sampler.sensor_reader,"read",return_value=(None,None,"driver_missing")), \
             patch.object(agent,"read_lhm_cpu_temp",return_value=(None,None)), \
             patch.object(agent,"read_psutil_cpu_temp",return_value=(None,None)), \
             patch.object(sampler.wmi,"read",return_value=45):
            self.assertEqual(sampler.read_cpu_temp(),(45,"wmi","WMI ThermalZone"))
    def test_switch_runtime_after_unavailable(self):
        from unittest.mock import MagicMock
        with patch.object(s,"helper_paths",return_value=[Path("framework/DeskPanelSensors.exe"),Path("DeskPanelSensors.exe")]):
            runner=s.SensorReader()
            proc=MagicMock()
            proc.poll.return_value=None
            runner.proc=proc
            runner.started=s.time.monotonic()
            runner.latest=(None,None,"unavailable")
            runner.received=s.time.monotonic()
            runner.bad_samples=3
            # Exercise the direct helper path regardless of a developer PC's
            # installed driver, privileged bridge or session activity event.
            with patch.object(runner, "_signal_active"), patch.object(s, "bridge_read", return_value=None), \
                 patch.object(s, "driver_installed", return_value=False), \
                 patch.object(s.subprocess, "Popen", side_effect=OSError):
                runner.read()
            self.assertEqual(runner.index,1)
            self.assertEqual(runner.path,Path("DeskPanelSensors.exe"))
            proc.terminate.assert_called_once()
    def test_protected_reading(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            self.assertIsNone(bridge.bridge_read(root))
            p=root/"reading.json"
            p.write_text('{"temp_c":55,"label":"CPU Package","status":"ok"}')
            self.assertEqual(bridge.bridge_read(root), (55.0,"CPU Package","ok"))
            os.utime(p,(time.time()-30,time.time()-30))
            self.assertIsNone(bridge.bridge_read(root))
            p.write_text("x"*2049)
            self.assertIsNone(bridge.bridge_read(root))
    def test_permission_policy(self):
        runner=s.SensorReader(Path("DeskPanelSensors.exe"))
        with patch.object(s.os,"name","nt"), patch.object(s,"bridge_read",return_value=None), \
             patch.object(s,"driver_installed",return_value=True), patch.object(s,"is_admin",return_value=False), \
             patch.object(s.subprocess,"Popen") as start:
            self.assertEqual(runner.read(), (None,None,"permission_required"))
            start.assert_not_called()
        with patch.object(s.os,"name","nt"), patch.object(s,"bridge_read",return_value=(54,"CPU Package","ok")), \
             patch.object(s.subprocess,"Popen") as start:
            self.assertEqual(runner.read(),(54,"CPU Package","ok"))
            start.assert_not_called()
    def test_install_not_repeated(self):
        with patch.object(s,"driver_installed",return_value=True), patch.object(s.urllib.request,"urlopen") as dl:
            with self.assertRaises(RuntimeError): s.install_driver()
            dl.assert_not_called()
    def test_reject_wrong_download(self):
        import io
        with patch.object(s,"driver_installed",return_value=False), \
             patch.object(s.urllib.request,"urlopen",return_value=io.BytesIO(b"wrong")), \
             patch.object(s.subprocess,"run") as run:
            with self.assertRaises(RuntimeError): s.install_driver()
            run.assert_not_called()

class GpuTests(unittest.TestCase):
    def test_multi_gpu_merge_and_selection(self):
        from deskpanel.monitoring.gpu import parse_gpu_rows,merge_gpus,load_display_selection,save_display_selection
        import json
        amd={"id":"/gpu-amd/0","vendor":"amd","name":"AMD Radeon","usage_pct":63,"temp_c":55}
        nv={"id":"/gpu-nvidia/0","vendor":"nvidia","name":"NVIDIA GeForce MX","usage_pct":None,"temp_c":None}
        smi={"id":"nvidia:0","vendor":"nvidia","name":"NVIDIA GeForce MX","usage_pct":0,"temp_c":54}
        rows=parse_gpu_rows(json.dumps({"gpus":[amd,nv,amd]}))
        self.assertEqual(len(rows),2)
        result=merge_gpus(rows,[smi])
        self.assertEqual([g["usage_pct"] for g in result],[63,0])
        self.assertEqual([g["temp_c"] for g in result],[55,54])
        self.assertEqual(merge_gpus(rows[:1],[smi])[1]["id"],"nvidia:0")
        self.assertEqual(parse_gpu_rows(json.dumps({"gpus":[dict(amd,usage_pct=999,temp_c=None)]}))[0]["usage_pct"],None)
        self.assertIsNone(parse_gpu_rows('invalid'))
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"gpu-display.json"
            self.assertIsNone(load_display_selection(path))
            sampler=agent.Sampler(__import__("threading").Event(),gpu_settings=path)
            sampler.gpus=result
            sampler.set_gpu_display([amd["id"]])
            self.assertEqual(load_display_selection(path),[amd["id"]])
            with self.assertRaises(ValueError):sampler.set_gpu_display([])
            sampler.set_gpu_display(None)
            self.assertIsNone(load_display_selection(path))
    def test_amd_wddm_merge(self):
        from deskpanel.monitoring.gpu import fill_amd_temperatures
        amd={"id":"/gpu-amd/0","vendor":"amd","name":"AMD Radeon(TM) Graphics","usage_pct":63,"temp_c":None}
        nv={"id":"nvidia:0","vendor":"nvidia","name":"NVIDIA GeForce MX","usage_pct":0,"temp_c":54}
        wddm={"names":["AMD Radeon Graphics"],"temp_c":55}
        merged=fill_amd_temperatures([amd,nv],[wddm])
        self.assertEqual(merged,[dict(amd,temp_c=55.0,temp_source="wddm"),nv])
        self.assertIsNone(amd["temp_c"])
        self.assertEqual(fill_amd_temperatures([dict(amd,temp_c=52)],[wddm])[0]["temp_c"],52)
        for candidates in ([],[wddm,wddm],[dict(wddm,temp_c=None)],[dict(wddm,temp_c=0)],[dict(wddm,temp_c=126)],
                           [dict(wddm,names=["AMD Radeon RX 7600"])]):
            self.assertIsNone(fill_amd_temperatures([amd],candidates)[0]["temp_c"])
        self.assertIsNone(fill_amd_temperatures([amd,dict(amd,id="another")],[wddm])[0]["temp_c"])

    def test_amd_wddm_native_abi_and_handle_cleanup(self):
        import ctypes as C
        import deskpanel.monitoring.gpu as g
        self.assertEqual(C.sizeof(g._PerfData),64)
        self.assertEqual(g._PerfData.temperature.offset,56)
        self.assertEqual(C.sizeof(g._Adapter),20)
        self.assertEqual(C.sizeof(g._DeviceIds),28)
        self.assertEqual([g._temperature_deci_c(x) for x in (0,550,1251)],[None,55.0,None])
        api=MagicMock()
        def enum(ptr):
            req=C.cast(ptr,C.POINTER(g._EnumAdapters)).contents
            req.count=3
            for i in range(3):
                req.adapters[i].handle=i+1
                req.adapters[i].luid_low=i+1
            return 0
        def query(ptr):
            q=C.cast(ptr,C.POINTER(g._Query)).contents
            if q.kind==30:
                C.c_uint32.from_address(q.data).value=1
            elif q.kind==31:
                g._DeviceIds.from_address(q.data).vendor_id=0x1002 if q.handle!=2 else 0x10de
            elif q.kind==8:
                name="AMD Radeon Graphics".encode("utf-16-le")
                C.memmove(q.data,name,len(name))
            elif q.kind==62:
                if q.handle==3:return -1
                g._PerfData.from_address(q.data).temperature=550
            else:return -1
            return 0
        closed=[]
        api.D3DKMTEnumAdapters2.side_effect=enum
        api.D3DKMTQueryAdapterInfo.side_effect=query
        api.D3DKMTCloseAdapter.side_effect=lambda ptr:closed.append(C.cast(ptr,C.POINTER(g._Close)).contents.handle) or 0
        self.assertEqual(g._query_wddm_amd(api),[{"names":["AMD Radeon Graphics"],"temp_c":55.0},{"names":["AMD Radeon Graphics"],"temp_c":None}])
        self.assertEqual(closed,[1,2,3])

    @unittest.skipUnless(os.name=="nt","Windows WDDM integration")
    def test_wddm_native_query(self):
        from deskpanel.monitoring.gpu import read_wddm_amd
        self.assertIsInstance(read_wddm_amd(),list)

    @unittest.skipUnless(os.name=="nt","Windows helper integration")
    def test_packaged_gpu_protocol(self):
        import subprocess
        from deskpanel.monitoring.gpu import parse_gpu_rows
        for exe in (Path("build/sensors/DeskPanelSensors.exe"),Path("build/sensors/framework/DeskPanelSensors.exe")):
            if exe.is_file():
                p=subprocess.run([str(exe),"--gpu-once"],capture_output=True,text=True,errors="replace",timeout=35,check=True)
                self.assertIsNotNone(parse_gpu_rows(p.stdout.strip().splitlines()[-1]),p.stdout)

if __name__ == "__main__": unittest.main()

