"""Verify native layout in mobile-sized Chromium viewports with a stub native bridge."""
from pathlib import Path
from datetime import datetime, timezone
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
NATIVE = ROOT / 'android/app/src/main/assets/native.js'

def main():
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, args=['--no-sandbox'])
        for w,h in [(844,390), (740,310), (640,360), (1280,720), (1120,700), (1280,800)]:
            page = browser.new_page(viewport={'width':w,'height':h}, timezone_id='UTC')
            page.add_init_script("window.DeskPanelNative={configure(){},configureWeather(){},checkUpdate(){},unpair(){}}")
            page.goto((ROOT/'index.html').as_uri())
            page.wait_for_function("window.deskpanel !== undefined")
            page.add_script_tag(path=str(NATIVE))
            # Battery is device-local and remains between PC status and settings.
            for mode in ("pet", "hybrid", "control"):
                page.evaluate("(mode)=>window.deskpanel.setView(mode)", mode)
                for level, state, expected in [
                    (78, "charging", "78%"), (100, "full", "100%"),
                    (80, "plugged", "80%"), (12, "discharging", "12%"),
                    (0, "discharging", "0%"), (None, "unknown", "--%")
                ]:
                    page.evaluate("([level,state])=>window.deskpanelNativeBattery(level,state)", [level,state])
                    battery = page.locator("#nativeBattery")
                    assert battery.locator(".battery-percent").text_content() == expected
                    assert battery.get_attribute("data-state") == state
                    assert battery.locator(".battery-shell,.battery-fill").count() == 0
                    assert battery.locator(".battery-state").evaluate("e=>getComputedStyle(e).visibility") == ("visible" if state in ("charging","full","plugged") else "hidden")
                    # Stress longest connection label, at each supported display size.
                    geometry = page.evaluate("""() => {
                        const status = document.getElementById('modeLive');
                        status.textContent = 'Wi-Fi LIVE';
                        const rect = s => document.querySelector(s).getBoundingClientRect();
                        return { tabs:rect('.mode-tabs').right, live:rect('#modeLive').left,
                            liveRight:rect('#modeLive').right, battery:rect('#nativeBattery').left,
                            batteryRight:rect('#nativeBattery').right, settings:rect('#cornerBtn').left };
                    }""")
                    assert geometry["tabs"] <= geometry["live"], geometry
                    assert geometry["liveRight"] <= geometry["battery"], geometry
                    assert geometry["batteryRight"] <= geometry["settings"], geometry
                if mode != "pet":
                    footer = page.evaluate("""() => {
                        const rect = s => document.querySelector(s).getBoundingClientRect();
                        const deck=rect('.deck'),grid=rect('.deck-grid'),bar=rect('.deck-footer'),dots=rect('#deckPages');
                        return {deckTop:deck.top,gridTop:grid.top,gridBottom:grid.bottom,barTop:bar.top,
                            barBottom:bar.bottom,deckBottom:deck.bottom,centerDiff:Math.abs((dots.left+dots.right-deck.left-deck.right)/2)};
                    }""")
                    assert 0 <= footer["gridTop"] - footer["deckTop"] <= 5, footer
                    assert footer["gridBottom"] <= footer["barTop"] and footer["barBottom"] <= footer["deckBottom"], footer
                    assert footer["centerDiff"] <= 1, footer
            page.evaluate("window.deskpanel.setView('pet')")
            page.evaluate("window.deskpanelNativeBattery(78,'charging')")
            page.evaluate("window.deskpanelUpdateVersion('0.5.0-beta.32','')")
            assert page.locator("#nativeUpdateVersion").text_content()=="현재 버전 0.5.0-beta.32"
            page.evaluate("window.deskpanelUpdateVersion('0.5.0-beta.32','v0.5.0-beta.33')")
            assert page.locator("#nativeUpdateVersion").text_content()=="현재 버전 0.5.0-beta.32 → 0.5.0-beta.33 업데이트 가능"
            assert page.locator("#nativeUpdateButton").text_content()=="업데이트"
            page.evaluate("window.deskpanelUpdateVersion('0.5.0-beta.32','')")
            assert page.locator("#nativeUpdateButton").text_content()=="업데이트 확인"
            for weather in (False, True):
                if weather:
                    page.evaluate("window.deskpanelNativeWeather('현재 위치', -12, '구름 조금', false)")
                else:
                    page.evaluate("window.deskpanelNativeWeather('', null, '', false)")
                page.wait_for_timeout(100)
                data = page.evaluate("""() => {
                    for (const id of ['pcCpuVal','pcGpuVal']) document.getElementById(id).innerHTML='100<small>%</small>';
                    for (const id of ['pcCpuTempVal','pcGpuTempVal']) document.getElementById(id).innerHTML='100<small>°C</small>';
                    let r=s=>{let e=document.querySelector(s);if(!e)return null;let a=e.getBoundingClientRect();return {font:parseFloat(getComputedStyle(e).fontSize),left:a.left,top:a.top,right:a.right,bottom:a.bottom,height:a.height,width:a.width,display:getComputedStyle(e).display}};
                    return {header:r('.mode-head'),footer:r('.bezel-bottom'),screen:r('.screen'),panel:r('.panel'),clock:r('.clock'),hm:r('#clkHM'),ss:r('#clkSS'),date:r('.date-row'),clockWrap:r('.clock-wrap'),weather:r('#nativeWeather'),pc:r('#pcStatus'),summary:r('#pcStrip'),menu:r('#cornerBtn'),cpu:r('#pcCardCpu'),gpu:r('#pcCardGpu'),ram:r('#pcCardRam'),usage:r('#pcCpuVal'),temp:r('#pcCpuTempVal'),weatherTemp:r('#nativeWeather strong'),weatherIcon:r('#nativeWeather .weather-icon')};
                }""")
                assert data['footer']['display']=='none', data
                assert data['menu']['display']!='none', data
                assert data['clock']['display']=='none' and data['date']['width']==0, data
                assert data['pc']['top']>=data['panel']['top']-1, data
                assert 0<=data['summary']['top']-data['pc']['bottom']<=16, data
                assert data['summary']['bottom']<=data['screen']['bottom']+1, data
                assert data['pc']['top']>=data['header']['bottom']-1, data
                assert data['cpu']['height']>=53 and data['gpu']['height']>=53, data
                assert data['cpu']['bottom']<=data['ram']['top']+1, data
                assert data['usage']['right']<=data['temp']['left']+1 and data['temp']['right']<=data['cpu']['right']+1, data
                assert data['cpu']['top']<=data['usage']['top'] and data['usage']['bottom']<=data['cpu']['bottom'], data
                if weather:
                    assert data['weather']['display']!='none' and data['weather']['height']>0, data
                    assert data['weatherIcon'] is not None and data['weatherIcon']['width']>=18, data
                    assert data['weather']['bottom']<=data['pc']['top']+1, data
                else:
                    assert data['clockWrap']['display']=='none', data
                print(f"PASS {w}x{h} weather={weather} clock-free PC dashboard CPU card={data['cpu']['height']:.1f}px")
            # Hybrid fills the panel, preserves readable clock, and fits all cards in landscape.
            page.evaluate("window.deskpanel.setView('hybrid')")
            for weather in (False,True):
                page.evaluate("window.deskpanelNativeWeather('현재 위치', -12, '구름 조금', false)" if weather else "window.deskpanelNativeWeather('', null, '', false)")
                page.wait_for_timeout(100)
                hybrid=page.evaluate("""() => {
                    for (const id of ['pcCpuVal','pcGpuVal']) document.getElementById(id).innerHTML='100<small>%</small>';
                    for (const id of ['pcCpuTempVal','pcGpuTempVal']) document.getElementById(id).innerHTML='100<small>°C</small>';
                    const r=s=>{const e=document.querySelector(s),a=e.getBoundingClientRect();return {top:a.top,bottom:a.bottom,left:a.left,right:a.right,width:a.width,height:a.height,scroll:e.scrollWidth,client:e.clientWidth}};
                    return {panel:r('.panel'),clock:r('.clock-wrap'),hm:r('#clkHM'),ss:r('#clkSS'),date:r('.date-row'),weather:r('#nativeWeather'),status:r('#pcStatus'),cpu:r('#pcCardCpu'),gpu:r('#pcCardGpu'),ram:r('#pcCardRam'),ramMeter:r('#pcCardRam .pc-meter'),cpuVal:r('#pcCpuVal'),cpuTemp:r('#pcCpuTempVal'),grid:r('.deck-grid')};
                }""")
                assert 0<=hybrid['status']['top']-hybrid['clock']['bottom']<=14,hybrid
                assert 0<=hybrid['panel']['bottom']-hybrid['ram']['bottom']<=16,hybrid
                assert hybrid['ss']['right']<=hybrid['panel']['right']+1,hybrid
                assert hybrid['cpuVal']['right']<=hybrid['cpuTemp']['left']+1 and hybrid['cpuTemp']['right']<=hybrid['cpu']['right']+1,hybrid
                assert hybrid['cpu']['bottom']<=hybrid['gpu']['top'] and hybrid['gpu']['bottom']<=hybrid['ram']['top'],hybrid
                assert hybrid['cpu']['height']>=30 and abs(hybrid['cpu']['height']-hybrid['ram']['height'])<=2,hybrid
                assert hybrid['ramMeter']['width']>=hybrid['ram']['width']*.75,hybrid
                assert hybrid['panel']['right']<=hybrid['grid']['left'],hybrid
                if weather:
                    assert hybrid['weather']['top']>=hybrid['date']['bottom'] and hybrid['weather']['bottom']<=hybrid['status']['top'],hybrid
                    assert hybrid['weather']['width']>=hybrid['panel']['width']*.8,hybrid
                print(f"PASS hybrid {w}x{h}, weather={weather}, gap={hybrid['status']['top']-hybrid['clock']['bottom']:.1f}px, cards={hybrid['cpu']['height']:.1f}px")
            page.evaluate("window.deskpanel.setView('pet')")
            # All eight pixel weather states render a distinct, nonempty icon; no false
            # weather symbol appears when a reading is unavailable.
            icons = page.evaluate("""() => {
                const kinds={'맑음':'clear','구름 조금':'partly','흐림':'cloudy','안개':'fog',
                             '이슬비':'drizzle','비':'rain','눈':'snow','뇌우':'thunder'};
                const seen = [];
                for (const [condition,kind] of Object.entries(kinds)) {
                    window.deskpanelNativeWeather('현재 위치', -12, condition, false);
                    const icon=document.querySelector('#nativeWeather .weather-icon');
                    if (!icon || icon.dataset.kind!==kind ||
                        !Array.from(icon.getContext('2d').getImageData(0,0,16,16).data).some((v,i)=>i%4===3 && v>0)) return [];
                    seen.push(icon.toDataURL());
                }
                window.deskpanelNativeWeather('현재 위치', null, '위치 권한 설정', false);
                if(document.querySelector('#nativeWeather .weather-icon')) return [];
                return seen;
            }""")
            assert len(set(icons))==8, icons
            print(f'PASS {w}x{h} all 8 weather icons and missing-reading handling')
            # Exercise the real SIM RAM rendering, not just the presence of a DOM element.
            colors = []
            for percent in (46, 90):
                page.evaluate("""percent => {
                    const slider = document.getElementById('simRam');
                    slider.value = percent;
                    slider.dispatchEvent(new Event('input', {bubbles:true}));
                }""", percent)
                page.wait_for_timeout(550)
                meter = page.evaluate("""() => {
                    const fill = document.getElementById('pcRamFill'), track=fill.parentElement;
                    return {ratio:fill.getBoundingClientRect().width/track.getBoundingClientRect().width,
                        height:track.getBoundingClientRect().height,color:getComputedStyle(fill).backgroundColor,
                        label:document.getElementById('pcRamVal').textContent};
                }""")
                assert abs(meter['ratio'] - percent/100)<0.03, meter
                assert meter['height']>=7 and meter['color'] not in ('transparent','rgba(0, 0, 0, 0)'), meter
                assert meter['label']==str(percent)+'%', meter
                colors.append(meter['color'])
            assert colors[0]!=colors[1], colors
            print(f'PASS {w}x{h} RAM fill at 46%/90%, normal/warning colors {colors}')
            # Noon/midnight, saved choice, and AM/PM fit inside the clock at all tested sizes.
            page.evaluate("window.deskpanel.setView('hybrid')")
            for hour, expected in ((0,'AM'),(12,'PM'),(23,'PM')):
                page.clock.set_fixed_time(datetime(2026,12,26,hour,34,56,tzinfo=timezone.utc))
                page.evaluate("window.deskpanel.openDrawer()")
                page.locator('#clockFormatToggle').click()
                menu=page.locator('#clockFormatOptions')
                assert menu.is_visible()
                assert page.locator('#clockFormatToggle').evaluate("e=>getComputedStyle(e).borderRadius")=='8px'
                assert menu.evaluate("e=>{const r=e.getBoundingClientRect();return r.left>=0&&r.right<=innerWidth&&r.top>=0&&r.bottom<=innerHeight}")
                menu.locator('[data-value="24"]').click()
                page.locator('#clockFormatToggle').click()
                menu.locator('[data-value="12"]').click()
                assert menu.is_hidden() and page.locator('#clockFormatToggle').inner_text()=='AM / PM'

                page.evaluate("window.deskpanel.closeDrawer()")
                assert page.locator('#clkHM').inner_text() == f'{hour%12 or 12:02d}:34'
                assert page.locator('#clkPeriod').inner_text() == expected
                assert page.locator('#clkPeriod').is_visible()
                assert page.evaluate("""() => {
                  const c=document.querySelector('.clock').getBoundingClientRect(), p=document.querySelector('#clkPeriod').getBoundingClientRect();
                  return p.left >= c.left && p.right <= c.right+1 && p.top >= c.top-1 && p.bottom <= c.bottom+1;
                }""")
            page.reload()
            page.wait_for_function("window.deskpanel !== undefined")
            assert page.locator('#clockFormat').input_value() == '12'
            assert page.locator('#clkPeriod').is_visible()
            page.evaluate("window.deskpanel.openDrawer()")
            page.locator('#clockFormatToggle').click()
            page.locator('#clockFormatOptions [data-value="24"]').click()
            assert page.locator('#clkHM').inner_text() == '23:34'
            assert not page.locator('#clkPeriod').is_visible()
            print(f'PASS {w}x{h} 12/24-hour clock, persistence and boundaries')
            page.evaluate("window.deskpanel.closeDrawer()")
            for mode,count in (("hybrid",9),("control",15)):
                page.evaluate("mode => window.deskpanel.setView(mode)",mode)
                assert page.locator(".deck-key").count()==count
                assert not page.locator(".stage").is_visible()
                assert page.locator(".panel").is_visible()==(mode=="hybrid")
                assert page.evaluate("""() => {
                    const head=document.querySelector('.mode-head').getBoundingClientRect();
                    const screen=document.querySelector('.screen').getBoundingClientRect();
                    const keys=[...document.querySelectorAll('.deck-key')];
                    return keys.every(k=>{const r=k.getBoundingClientRect();return r.top>=head.bottom-1&&r.bottom<=screen.bottom+1&&r.right<=screen.right+1&&r.width>20&&r.height>20});
                }"""), mode
                page.evaluate("window.deskpanel.setPro(false)")
                assert page.locator("#deckEdit,#deckAutoProfile,#deckEditor").count()==0
                assert page.locator(".deck-key:not([disabled])").count()==0
                page.evaluate("window.deskpanel.setPro(true)")
            page.evaluate("window.deskpanel.setView('pet')")
            assert page.locator(".stage").is_visible()
            assert not page.locator(".deck").is_visible()
            print(f'PASS {w}x{h} three non-overlapping modes, read-only free control surface')
            page.close()
        # Real metrics transport and display filtering with AMD/NVIDIA adapters.
        from test_connection_resilience import MOCK
        for w,h in [(844,390),(740,310),(1280,720),(1280,800),(1600,1000)]:
            page=browser.new_page(viewport={"width":w,"height":h},timezone_id="UTC")
            page.add_init_script(MOCK.replace("gpus:[]","gpus:window.__gpuRows||[],gpu_display_ids:window.__gpuSelection||null,hardware:window.__hardware||{}"))
            page.add_init_script("window.DeskPanelNative={configure(){},configureWeather(){},checkUpdate(){},unpair(){}}")
            page.clock.install()
            page.goto((ROOT/"index.html").as_uri())
            page.add_script_tag(path=str(NATIVE))
            page.evaluate("""window.__gpuRows=[{id:'/gpu-amd/0',vendor:'amd',name:'AMD Radeon',usage_pct:63,temp_c:55},{id:'/gpu-nvidia/0',vendor:'nvidia',name:'NVIDIA GeForce MX',usage_pct:0,temp_c:54}];
                window.__hardware={cpu:[{manufacturer:'AMD',model:'AMD Ryzen 7 7800X3D'}],memory:[{manufacturer:'Samsung',model:'M323R2GA3BB0-CQK'},{manufacturer:'Samsung',model:'M323R2GA3BB0-CQK'}],boards:[{manufacturer:'ASUS',model:'TUF GAMING B650-PLUS'}]};
                window.deskpanel.setSource('live');window.deskpanel.setView('hybrid')""")
            page.clock.run_for(4000)
            assert page.locator(".gpu-detail .gpu-usage").all_text_contents()==["63%","0%"]
            assert page.locator(".gpu-detail .gpu-temp").all_text_contents()==["55°C","54°C"]
            page.evaluate("window.deskpanelNativeWeather('현재 위치', -5, '맑음', false)")
            for mode in ("hybrid","pet"):
                page.evaluate("m=>window.deskpanel.setView(m)",mode);page.clock.run_for(100)
                assert page.locator("#multiGpuRows").is_visible()
                if mode == "pet":
                    assert page.locator("#pcCpuModel").text_content()=="AMD Ryzen 7 7800X3D"
                    assert page.locator("#pcRamModel").text_content()=="Samsung M323R2GA3BB0-CQK ×2"
                    assert page.locator("#pcBoardName").text_content()=="ASUS TUF GAMING B650-PLUS"
                    assert page.locator(".gpu-detail .hardware-model").all_text_contents()==["AMD Radeon","NVIDIA GeForce MX"]
                    page.locator("#pcBoardCell").click()
                    details=page.locator("#hardwareDetails")
                    assert details.is_visible() and "M323R2GA3BB0-CQK" in details.inner_text() and "ASUS" in details.inner_text()
                    details.get_by_role("button",name="닫기").click()
                    assert details.count()==0
                size=page.evaluate("""() => {
                    const gpu=document.querySelector('#multiGpuRows').getBoundingClientRect(), ram=document.querySelector('#pcCardRam').getBoundingClientRect(), panel=document.querySelector('.panel').getBoundingClientRect();
                    const rows=[...document.querySelectorAll('.gpu-detail')].map(e=>e.getBoundingClientRect());
                    return {rows:rows.map(r=>({top:r.top,bottom:r.bottom,height:r.height})),gpu:{top:gpu.top,bottom:gpu.bottom,height:gpu.height},ramBottom:ram.bottom,panelBottom:panel.bottom};
                }""")
                rows=size["rows"]
                assert len(rows)==2 and rows[0]["bottom"]<=rows[1]["top"]+1 and rows[1]["bottom"]<=size["gpu"]["bottom"]+4 and size["ramBottom"]<=size["panelBottom"]+2, (w,h,mode,size)
                if mode=="hybrid":
                    assert page.evaluate("""() => {
                        const cpu=document.querySelector('#pcCardCpu'),cpuBar=document.querySelector('#pcCardCpu .pc-meter').getBoundingClientRect(),cr=cpu.getBoundingClientRect();
                        const cpuFont=getComputedStyle(cpu.querySelector('.pc-usage')).fontSize;
                        const cpuTempFont=getComputedStyle(cpu.querySelector('.pc-temp')).fontSize;
                        return [...document.querySelectorAll('.gpu-detail')].every(row=>{
                            const r=row.getBoundingClientRect(),bar=row.querySelector('.pc-meter').getBoundingClientRect();
                            return Math.abs(r.left-cr.left)<2&&Math.abs(r.width-cr.width)<2&&Math.abs(bar.left-cpuBar.left)<2&&Math.abs(bar.width-cpuBar.width)<2
                                &&getComputedStyle(row.querySelector('.gpu-usage')).fontSize===cpuFont
                                &&getComputedStyle(row.querySelector('.gpu-temp')).fontSize===cpuTempFont;
                        });
                    }"""), (w,h,"full-width aligned GPU cards")

            page.evaluate("window.__gpuRows[0].temp_c=91;window.__gpuSelection=['/gpu-nvidia/0']")
            page.clock.run_for(4500)
            assert not page.locator("#multiGpuRows").is_visible()
            assert page.locator("#pcGpuVal").inner_text()=="0%"
            assert page.locator("#pcGpuTempVal").inner_text()=="54°C"
            assert page.evaluate("window.deskpanel.state().pc.metrics.temp")==91
            page.evaluate("window.__gpuRows[0].usage_pct=null;window.__gpuRows[0].temp_c=null;window.__gpuSelection=null")
            page.clock.run_for(4500)
            assert page.locator(".gpu-detail .gpu-usage").first.inner_text()=="—"
            assert page.locator(".gpu-detail .gpu-temp").first.inner_text()=="—"
            page.close()
            print(f"PASS {w}x{h} dual GPU values, display selection, all-GPU heat, unavailable sensors and layout")
        browser.close()
if __name__ == '__main__': main()

