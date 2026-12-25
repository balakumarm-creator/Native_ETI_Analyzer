"""Native ETI(NI) prototype, no ETISnoop. Python 3.10+; PyQt6 GUI optional.
Raw ETI frames only. Service discovery is best-effort and reports uncertainty.
"""
import argparse, json, struct, sys, traceback, threading, time, math
from pathlib import Path
from eti_pad_pipeline import decode_mp2_pad
from dabplus_pad import decode_dabplus_stream
from eti_html_report_enhanced import write_html_report

FRAME=6144
SYNC={bytes.fromhex('f8c549'),bytes.fromhex('073ab6')}

def crc_ccitt(data):
    c=0xffff
    for b in data:
        c ^= b<<8
        for _ in range(8): c=((c<<1)^0x1021) & 0xffff if c&0x8000 else (c<<1)&0xffff
    return c

def frames(path, limit):
    with open(path,'rb') as f:
        head=f.read(FRAME*2)
        offset=next((i for i in range(len(head)-FRAME) if head[i+1:i+4] in SYNC and head[i+FRAME+1:i+FRAME+4] in SYNC),None)
        if offset is None: raise ValueError('Fixed-size ETI(NI) sync not found; ETI(NA)/EDI unsupported')
        f.seek(offset)
        for n in (range(limit) if limit and limit > 0 else __import__("itertools").count()):
            b=f.read(FRAME)
            if len(b)<FRAME: break
            yield n,b

def parse_frame(b):
    if b[1:4] not in SYNC: raise ValueError('Frame synchronization error')
    nst=b[5]&0x7f
    ficf=(b[5]>>7)&1
    mid=(b[6]>>3)&3
    fl=((b[6]&7)<<8)|b[7]
    if nst>64: raise ValueError('Invalid NST')
    # ETI header: SYNC(4), FC(4), STC(4*NST), EOH(4), MST(FIC+streams)
    stcs=[]
    for i in range(nst):
        v=int.from_bytes(b[8+4*i:12+4*i],'big')
        stcs.append({'position':i,'subchid':(v>>26)&63,'sad':(v>>16)&1023,
                     'tpl':(v>>10)&63,'stl':v&1023,'bytes':(v&1023)*8})
    start=8+4*nst+4
    fic_bytes=0 if not ficf else (128 if mid==3 else 96)
    end=start+fic_bytes+sum(s['bytes'] for s in stcs)
    if end>FRAME: raise ValueError('Stream payload exceeds ETI frame')
    fic=b[start:start+fic_bytes]
    cursor=start+fic_bytes
    streams=[]
    for s in stcs:
        streams.append(b[cursor:cursor+s['bytes']]); cursor+=s['bytes']
    return {'fct':b[4],'nst':nst,'ficf':ficf,'mid':mid,'fl':fl,'stcs':stcs,'fic':fic,'streams':streams}

def decode_figs(fic, catalog):
    # Each FIB is 30 bytes data + 2 bytes CRC. FIG type/length in first octet.
    for pos in range(0,len(fic)-31,32):
        fib=fic[pos:pos+32]
        if (crc_ccitt(fib[:30]) ^ 0xffff) != int.from_bytes(fib[30:32],'big'):
            catalog['fib_crc_errors']+=1; continue
        catalog['valid_fibs']+=1
        off=0
        while off<30:
            h=fib[off]
            if h==0xff: break
            typ=h>>5; length=h&31
            if not length or off+1+length>30: break
            p=fib[off+1:off+1+length]
            try:
                if typ==0 and len(p)>=2:
                    ext=p[0]&31
                    if ext==0 and len(p)>=3: catalog['ensemble_id']=f'0x{int.from_bytes(p[1:3],"big"):04X}'
                    if ext==1: # short-form subchannel entries, long-form skipped
                        q=1
                        while q+2<len(p):
                            sid=p[q]>>2
                            longform=bool(p[q+2]&0x80)
                            size=4 if longform else 3
                            if q+size>len(p): break
                            catalog['subchannels'][str(sid)]={'start_address':((p[q]&3)<<8)|p[q+1], 'long_form':longform}
                            q+=size
                    if ext==2:
                        catalog['service_organization_seen']=True
                if typ==1 and len(p)>=19:
                    ext=p[0]&7
                    if ext==0:
                        catalog['ensemble_label']=p[3:19].decode('latin-1').rstrip('\x00 ')
                    if ext==1 and len(p)>=21:
                        sid=int.from_bytes(p[1:3],'big')
                        catalog['services'][f'0x{sid:04X}']=p[3:19].decode('latin-1').rstrip('\x00 ')
            except (IndexError,ValueError): pass
            off+=1+length

class AnalysisCancelled(Exception):
    pass

def analyze(path, position=0, limit=0, output='results', codec='auto', progress=None, cancel_event=None):
    def check():
        if cancel_event is not None and cancel_event.is_set():
            raise AnalysisCancelled('Cancelled by user')
    def notify(percent, stage):
        if progress is not None:
            progress(max(0, min(100, int(percent))), stage)
    check()
    notify(0, 'Starting ETI analysis')
    out=Path(output); out.mkdir(parents=True,exist_ok=True)
    catalog={'ensemble_id':None,'ensemble_label':None,'services':{},'subchannels':{},
             'service_organization_seen':False,'valid_fibs':0,'fib_crc_errors':0,
             'frames':0,'frame_errors':0,'streams':[]}
    raw=out/f'{Path(path).stem}_sub{position}.bin'
    expected=max(1, min(limit, Path(path).stat().st_size // FRAME) if limit else Path(path).stat().st_size // FRAME)
    try:
        with raw.open('wb') as stream:
            for n, b in frames(path, limit):
                check()
                if n % 100 == 0:
                    notify(5 + 35*n/expected, f'Extracting ETI: {n}/{expected} frames')
                try:
                    frame=parse_frame(b)
                except ValueError:
                    catalog['frame_errors']+=1
                    continue
                catalog['frames']+=1
                if not catalog['streams']:
                    catalog['streams']=frame['stcs']
                decode_figs(frame['fic'],catalog)
                if position >= len(frame['streams']):
                    raise ValueError('Selected subchannel position not present')
                stream.write(frame['streams'][position])
    except BaseException:
        raw.unlink(missing_ok=True)
        raise
    check()
    notify(40, 'Decoding DLS / DL+ / SLS PAD')
    if not catalog['frames']: raise ValueError('No valid ETI frames')
    result={'eti_file':str(path),'subchannel_position':position,'codec':'unknown',
            'messages':[],'slides':[],'dls_diagnostics':{},'native_eti':catalog,
            'limitations':['FIG 0/2 component mapping incomplete; labels may not map to selected stream',
                           'DAB+ AU and MOT parsing are experimental; no real ETI validation']}
    failures=[]
    for kind,decoder in [('DAB MP2',decode_mp2_pad),('DAB+ AAC',decode_dabplus_stream)]:
        if codec!='auto' and codec!=('mp2' if kind=='DAB MP2' else 'dabplus'): continue
        try:
            decoded=decoder(raw,service_id=f'position:{position}',output_dir=out/'slides')
            result.update(decoded); result['codec']=kind
            break
        except Exception as exc: failures.append(f'{kind}: {exc}')
    check()
    notify(65, 'Collecting ensemble FIGs')
    result['decode_warnings']=failures
    result['dlplus_tags'] = [{**m['dlplus_tag'], 'elapsed_seconds':m.get('time_seconds'), 'audio_frame':m.get('audio_frame'), 'service_id':m.get('service_id')} for m in result.get('messages', []) if isinstance(m,dict) and 'dlplus_tag' in m]
    from fig_interactive_report_extended import collect
    result['fig_analysis'] = collect(path, limit)
    check()
    notify(80, 'Mapping services')
    from service_mapping import map_services
    from per_service_fig import summarize
    mapping = map_services(path, limit)
    check()
    notify(95, 'Generating reports')
    result['per_service_fig'] = summarize(result['fig_analysis'], mapping['rows'])
    result['service_catalog'] = mapping['rows']
    result['ensemble_id'] = mapping.get('ensemble_id') or catalog.get('ensemble_id')
    result['frames_processed'] = catalog['frames']
    matches = [r for r in mapping['rows'] if r.get('eti_position') == position]
    if len(matches) == 1:
        selected = matches[0]
        result['service_id'] = selected['service_id']
        result['service_label'] = selected.get('label') or selected['service_id']
        result['subchannel_id'] = selected.get('subchannel_id')
    else:
        result['service_id'] = None
        result['service_label'] = None
        result['service_mapping_warning'] = ('No unique service mapping for ETI position ' + str(position))

    result['decode_status']='decoded' if result['codec']!='unknown' else 'not decoded (not evidence of absent PAD)'
    check()
    jsonfile=out/f'{Path(path).stem}_sub{position}_report.json'
    jsonfile.write_text(json.dumps(result,indent=2,default=str),encoding='utf-8')
    result['html_report']=write_html_report(result,out/f'{Path(path).stem}_sub{position}_report.html')
    notify(100, 'Complete')
    return result

def gui():
    from PyQt6.QtWidgets import (QApplication,QWidget,QVBoxLayout,QHBoxLayout,QPushButton,QLineEdit,
                                 QLabel,QSpinBox,QComboBox,QFileDialog,QTextEdit,QMessageBox,QTableWidget,QTableWidgetItem,QAbstractItemView,QProgressBar,QGroupBox,QHeaderView,QSplitter)
    from PyQt6.QtCore import QThread,pyqtSignal,QTimer,QSettings
    from PyQt6.QtGui import QPalette,QColor
    class Worker(QThread):
        done=pyqtSignal(object)
        failed=pyqtSignal(str)
        progress=pyqtSignal(int,str)
        cancelled=pyqtSignal()
        def __init__(self,args):
            super().__init__()
            self.args=args
            self.stop_event=threading.Event()
        def cancel(self):
            self.stop_event.set()
        def run(self):
            try:
                result=analyze(*self.args, progress=self.progress.emit, cancel_event=self.stop_event)
                self.done.emit(result)
            except AnalysisCancelled:
                self.cancelled.emit()
            except Exception:
                self.failed.emit(traceback.format_exc())
    class MapWorker(QThread):
        done=pyqtSignal(object); failed=pyqtSignal(str)
        def __init__(self,path): super().__init__(); self.path=path
        def run(self):
            try:
                from service_mapping import map_services
                self.done.emit(map_services(self.path))
            except Exception:self.failed.emit(traceback.format_exc())
    class Window(QWidget):
        def __init__(self):
            super().__init__(); self.setWindowTitle('Native ETI Analyzer | Engineering Workspace'); self.resize(1100,760)
            v=QVBoxLayout(self); v.setSpacing(12); v.setContentsMargins(22,18,22,18)
            title=QLabel('Native ETI Analyzer'); title.setObjectName('pageTitle'); v.addWidget(title)
            subtitle=QLabel('DAB / DAB+  |  FIC & FIG  |  DLS / DL+ / SLS  |  HTML reports'); subtitle.setObjectName('subtitle'); v.addWidget(subtitle)
            self.theme_button=QPushButton('Dark mode'); self.theme_button.setCheckable(True)
            self.theme_button.setToolTip('Switch between light and dark appearance')
            self.theme_button.toggled.connect(self.toggle_theme)
            v.addWidget(self.theme_button,0)
            row=QHBoxLayout(); self.path=QLineEdit(); self.path.setPlaceholderText('Select an ETI(NI) recording...'); row.addWidget(QLabel('ETI file'));row.addWidget(self.path)
            browse=QPushButton('Browse');browse.clicked.connect(self.browse);row.addWidget(browse);v.addLayout(row)
            row=QHBoxLayout();row.addWidget(QLabel('Service'))
            self.services=QComboBox();self.services.addItem('Manual subchannel selection',None)
            self.services.currentIndexChanged.connect(self.service_changed);row.addWidget(self.services,1)
            self.discover=QPushButton('Discover services');self.discover.clicked.connect(self.discover_services);row.addWidget(self.discover)
            v.addLayout(row)
            row=QHBoxLayout();row.addWidget(QLabel('Subchannel position'));self.pos=QSpinBox();self.pos.setRange(0,63);row.addWidget(self.pos)
            row.addWidget(QLabel('Frames'));self.count=QSpinBox();self.count.setRange(0,1000000);self.count.setSpecialValueText("Full recording");self.count.setValue(0);row.addWidget(self.count)
            self.codec=QComboBox();self.codec.addItems(['auto','mp2','dabplus']);row.addWidget(self.codec);v.addLayout(row)
            row=QHBoxLayout();self.go=QPushButton('Analyze + HTML report');self.go.clicked.connect(self.run_analysis);row.addWidget(self.go)
            self.output=QLineEdit(str(Path.cwd()/'reports'));self.output.setPlaceholderText('Output directory');row.addWidget(self.output)
            self.cancel_button=QPushButton('Cancel')
            self.cancel_button.setEnabled(False)
            self.cancel_button.clicked.connect(self.cancel_analysis)
            row.addWidget(self.cancel_button)
            v.addLayout(row)
            self.progressbar=QProgressBar()
            self.progressbar.setRange(0,100); self.progressbar.setValue(0); self.progressbar.setFormat('%p% complete')
            self.stage_label=QLabel('Ready')
            self.time_label=QLabel('Elapsed: 00:00:00 | ETA: --:--:--')
            v.addWidget(self.progressbar)
            v.addWidget(self.stage_label)
            v.addWidget(self.time_label)
            self.started_at=None
            self.timer=QTimer(self)
            self.timer.setInterval(1000)
            self.timer.timeout.connect(self.refresh_time)
            self.table=QTableWidget(0,6)
            self.table.setHorizontalHeaderLabels(['Ensemble ID','Service','Service ID','SubChId','ETI Position','Bitrate (kbps)'])
            self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
            self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
            self.table.cellClicked.connect(self.table_selected)
            self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
            self.table.setAlternatingRowColors(True)
            splitter=QSplitter()
            services_panel=QGroupBox('Discovered services'); sv=QVBoxLayout(services_panel); sv.addWidget(self.table)
            splitter.addWidget(services_panel)
            self.text=QTextEdit();self.text.setReadOnly(True);self.text.setPlaceholderText('Analysis results and diagnostics will appear here.')
            results_panel=QGroupBox('Analysis details'); rv=QVBoxLayout(results_panel);rv.addWidget(self.text)
            splitter.addWidget(results_panel);splitter.setSizes([580,420]);v.addWidget(splitter,1)
        def toggle_theme(self, enabled):
            self.theme_button.setText('Light mode' if enabled else 'Dark mode')
            apply_theme(enabled)
            QSettings('NativeETIAnalyzer', 'Desktop').setValue('dark_mode', enabled)
        def browse(self):
            p,_=QFileDialog.getOpenFileName(self,'Open ETI recording','','ETI files (*.eti *.ni *.raw);;All files (*)')
            if p:
                self.path.setText(p)
                self.discover_services()
        def discover_services(self):
            if not Path(self.path.text()).is_file():
                self.text.setPlainText('Choose an existing ETI file first.');return
            self.discover.setEnabled(False)
            self.text.setPlainText('Reading FIC and service mapping...')
            self.mapper=MapWorker(self.path.text())
            self.mapper.done.connect(self.mapping_done)
            self.mapper.failed.connect(self.mapping_failed)
            self.mapper.start()
        def mapping_done(self,r):
            self.discover.setEnabled(True)
            self.services.blockSignals(True)
            self.services.clear();self.services.addItem('Manual subchannel selection',None)
            for row in sorted(r['rows'],key=lambda x:(x['label'].lower(),x['service_id'])):
                pos=row['eti_position']
                self.services.addItem(f"{row['label'] or row['service_id']} | {row['service_id']} | SubCh {row['subchannel_id']} | ETI {pos if pos is not None else 'N/A'}",pos)
            self.services.blockSignals(False)
            self.table.setRowCount(len(r['rows']))
            for i,row in enumerate(r['rows']):
                vals=[r.get('ensemble_id') or 'N/A',row['label'],row['service_id'],str(row['subchannel_id']),
                      str(row['eti_position']) if row['eti_position'] is not None else 'N/A',
                      str(row.get('bitrate_kbps','N/A'))]
                for j,val in enumerate(vals):self.table.setItem(i,j,QTableWidgetItem(val))
            self.table.resizeColumnsToContents()
            self.text.setPlainText(f"Mapped {r['mapped_services']} services. Select a service to set its ETI stream position.\n"+json.dumps(r['unmapped_labels'],indent=2))
        def mapping_failed(self,error):
            self.discover.setEnabled(True);self.text.setPlainText(error)
        def table_selected(self,row,column):
            position=self.table.item(row,4).text()
            if position.isdigit():
                self.pos.setValue(int(position))
                sid=self.table.item(row,2).text()
                for i in range(self.services.count()):
                    if sid in self.services.itemText(i):
                        self.services.setCurrentIndex(i);break
        def service_changed(self,index):
            pos=self.services.itemData(index)
            if pos is not None:self.pos.setValue(int(pos))
        @staticmethod
        def format_seconds(value):
            value=max(0,int(value))
            h, remainder=divmod(value,3600)
            m, sec=divmod(remainder,60)
            return f'{h:02d}:{m:02d}:{sec:02d}'
        def refresh_time(self):
            if self.started_at is None:
                return
            elapsed=time.monotonic()-self.started_at
            pct=self.progressbar.value()
            eta='calculating...'
            if 5 <= pct < 100 and elapsed >= 5:
                eta=self.format_seconds(elapsed*(100-pct)/pct)
            elif pct == 100:
                eta='00:00:00'
            self.time_label.setText(f'Elapsed: {self.format_seconds(elapsed)} | ETA: {eta} (approx.)')
        def on_progress(self,pct,stage):
            self.progressbar.setValue(pct)
            self.stage_label.setText(stage)
            self.refresh_time()
        def run_analysis(self):
            if not Path(self.path.text()).is_file():
                self.text.setPlainText('Choose an existing ETI file first.')
                return
            self.go.setEnabled(False)
            self.cancel_button.setEnabled(True)
            self.progressbar.setValue(0)
            self.stage_label.setText('Starting')
            self.text.setPlainText('Analyzing...')
            self.started_at=time.monotonic()
            self.timer.start()
            self.worker=Worker((self.path.text(),self.pos.value(),self.count.value(),self.output.text(),self.codec.currentText()))
            self.worker.progress.connect(self.on_progress)
            self.worker.done.connect(self.finished)
            self.worker.failed.connect(self.failed)
            self.worker.cancelled.connect(self.analysis_cancelled)
            self.worker.start()
        def cancel_analysis(self):
            self.cancel_button.setEnabled(False)
            self.stage_label.setText('Cancellation requested...')
            self.worker.cancel()
        def end_run(self,status):
            self.timer.stop()
            self.refresh_time()
            self.stage_label.setText(status)
            self.go.setEnabled(True)
            self.cancel_button.setEnabled(False)
        def finished(self,result):
            self.progressbar.setValue(100)
            self.end_run('Complete')
            self.text.setPlainText(json.dumps(result,indent=2,default=str))
        def failed(self,error):
            self.end_run('Failed')
            self.text.setPlainText(error)
        def analysis_cancelled(self):
            self.end_run('Cancelled')
            self.text.setPlainText('Cancelled before report generation; partial extracted stream removed if cancelled during extraction.')
    app=QApplication(sys.argv)
    app.setStyle('Fusion')
    LIGHT_STYLE = """
        QWidget { background:#f5f7fb; color:#172b4d; font-family:'Segoe UI'; font-size:10pt; }
        QLabel#pageTitle { font-size:23pt; font-weight:700; color:#102a43; }
        QLabel#subtitle { color:#627d98; font-size:10pt; margin-bottom:8px; }
        QGroupBox { background:white; border:1px solid #dbe4ee; border-radius:10px; margin-top:12px; padding:10px; font-weight:600; }
        QGroupBox::title { subcontrol-origin:margin; left:12px; padding:0 6px; }
        QLineEdit,QTextEdit,QTableWidget { background:white; color:#172b4d; border:1px solid #cbd5e1; border-radius:6px; padding:6px; selection-background-color:#2563eb; selection-color:#ffffff; }


        QLineEdit:focus { border:2px solid #2563eb; }
        QPushButton { background:white; border:1px solid #cbd5e1; border-radius:7px; padding:9px 14px; font-weight:600; }
        QPushButton:hover { background:#eaf2ff; border-color:#60a5fa; }
        QPushButton:disabled { color:#94a3b8; background:#edf2f7; }
        QPushButton#primary { background:#2563eb; color:white; border:1px solid #2563eb; }
        QPushButton#primary:hover { background:#1d4ed8; }
        QPushButton#danger { color:#b42318; border-color:#fda29b; }
        QProgressBar { background:#e2e8f0; border:0; border-radius:7px; height:16px; text-align:center; }
        QProgressBar::chunk { background:#2563eb; border-radius:7px; }
        QHeaderView::section { background:#eaf0f8; border:0; padding:8px; font-weight:600; }
        QTableWidget { gridline-color:#e5eaf1; alternate-background-color:#f8fafc; }
    """
    DARK_STYLE = """
        QWidget { background:#101827; color:#e5edf8; font-family:'Segoe UI'; font-size:10pt; }
        QLabel#pageTitle { font-size:23pt; font-weight:700; color:#f8fafc; }
        QLabel#subtitle { color:#9fb3c8; font-size:10pt; margin-bottom:8px; }
        QGroupBox { background:#172336; border:1px solid #33445d; border-radius:10px; margin-top:12px; padding:10px; font-weight:600; }
        QGroupBox::title { subcontrol-origin:margin; left:12px; padding:0 6px; }
        QLineEdit,QTextEdit,QTableWidget { background:#1b2a40; color:#f1f5f9; border:1px solid #42536a; border-radius:6px; padding:6px; selection-background-color:#2563eb; selection-color:white; }


        QLineEdit:focus { border:2px solid #60a5fa; }

        QPushButton { background:#24364d; color:#e5edf8; border:1px solid #52647c; border-radius:7px; padding:9px 14px; font-weight:600; }
        QPushButton:hover { background:#304967; border-color:#60a5fa; }
        QPushButton:disabled { color:#8090a5; background:#1b2839; }
        QPushButton#primary { background:#2563eb; color:white; border:1px solid #3b82f6; }
        QPushButton#primary:hover { background:#1d4ed8; }
        QPushButton#danger { color:#fda29b; border-color:#b45353; }
        QProgressBar { background:#28374b; color:white; border:0; border-radius:7px; height:16px; text-align:center; }
        QProgressBar::chunk { background:#3b82f6; border-radius:7px; }
        QHeaderView::section { background:#283a52; color:#f1f5f9; border:0; padding:8px; font-weight:600; }
        QTableWidget { gridline-color:#33445d; alternate-background-color:#213149; }
        QScrollBar { background:#172336; }
    """
    def apply_theme(dark):
        app.setStyleSheet(DARK_STYLE if dark else LIGHT_STYLE)
        pal=app.palette()
        fg='#f1f5f9' if dark else '#172b4d'
        bg='#1b2a40' if dark else '#ffffff'
        btn='#30445e' if dark else '#e2e8f0'
        for role,color in ((QPalette.ColorRole.Base,bg),(QPalette.ColorRole.Text,fg),
                           (QPalette.ColorRole.Button,btn),(QPalette.ColorRole.ButtonText,fg),
                           (QPalette.ColorRole.WindowText,fg),
                           (QPalette.ColorRole.Highlight,'#2563eb'),
                           (QPalette.ColorRole.HighlightedText,'#ffffff')):
            pal.setColor(role,QColor(color))
        app.setPalette(pal)
    apply_theme(False)
    w=Window();w.go.setObjectName('primary');w.cancel_button.setObjectName('danger');w.theme_button.setChecked(QSettings('NativeETIAnalyzer','Desktop').value('dark_mode',False,type=bool));w.show();sys.exit(app.exec())

if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('file',nargs='?');a.add_argument('--subchannel',type=int,default=0)
    a.add_argument('--frames',type=int,default=0);a.add_argument('--output-dir',default='reports')
    a.add_argument('--codec',choices=['auto','mp2','dabplus'],default='auto');args=a.parse_args()
    if args.file: print(json.dumps(analyze(args.file,args.subchannel,args.frames,args.output_dir,args.codec),indent=2,default=str))
    else: gui()
