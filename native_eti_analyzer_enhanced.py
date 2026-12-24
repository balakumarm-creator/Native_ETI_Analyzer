"""Native ETI(NI) prototype, no ETISnoop. Python 3.10+; PyQt6 GUI optional.
Raw ETI frames only. Service discovery is best-effort and reports uncertainty.
"""
import argparse, json, struct, sys, traceback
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

def analyze(path, position=0, limit=0, output='results', codec='auto'):
    out=Path(output); out.mkdir(parents=True,exist_ok=True)
    catalog={'ensemble_id':None,'ensemble_label':None,'services':{},'subchannels':{},
             'service_organization_seen':False,'valid_fibs':0,'fib_crc_errors':0,
             'frames':0,'frame_errors':0,'streams':[]}
    raw=out/f'{Path(path).stem}_sub{position}.bin'
    with raw.open('wb') as stream:
        for _,b in frames(path,limit):
            try: p=parse_frame(b)
            except ValueError:
                catalog['frame_errors']+=1; continue
            catalog['frames']+=1
            if not catalog['streams']: catalog['streams']=p['stcs']
            decode_figs(p['fic'],catalog)
            if position>=len(p['streams']): raise ValueError('Selected subchannel position not present')
            stream.write(p['streams'][position])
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
    result['decode_warnings']=failures
    result['dlplus_tags'] = [{**m['dlplus_tag'], 'elapsed_seconds':m.get('time_seconds'), 'audio_frame':m.get('audio_frame'), 'service_id':m.get('service_id')} for m in result.get('messages', []) if isinstance(m,dict) and 'dlplus_tag' in m]
    from fig_interactive_report_extended import collect
    result['fig_analysis'] = collect(path, limit)
    from service_mapping import map_services
    from per_service_fig import summarize
    mapping = map_services(path, limit)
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
    jsonfile=out/f'{Path(path).stem}_sub{position}_report.json'
    jsonfile.write_text(json.dumps(result,indent=2,default=str),encoding='utf-8')
    result['html_report']=write_html_report(result,out/f'{Path(path).stem}_sub{position}_report.html')
    return result

def gui():
    from PyQt6.QtWidgets import (QApplication,QWidget,QVBoxLayout,QHBoxLayout,QPushButton,QLineEdit,
                                 QLabel,QSpinBox,QComboBox,QFileDialog,QTextEdit,QMessageBox,QTableWidget,QTableWidgetItem,QAbstractItemView)
    from PyQt6.QtCore import QThread,pyqtSignal
    class Worker(QThread):
        done=pyqtSignal(object); failed=pyqtSignal(str)
        def __init__(self,args): super().__init__(); self.args=args
        def run(self):
            try:self.done.emit(analyze(*self.args))
            except Exception:self.failed.emit(traceback.format_exc())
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
            super().__init__(); self.setWindowTitle('Native ETI Analyzer - Experimental'); self.resize(820,570)
            v=QVBoxLayout(self); row=QHBoxLayout(); self.path=QLineEdit(); row.addWidget(QLabel('ETI file'));row.addWidget(self.path)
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
            self.output=QLineEdit(str(Path.cwd()/'reports'));row.addWidget(self.output);v.addLayout(row)
            self.table=QTableWidget(0,6)
            self.table.setHorizontalHeaderLabels(['Ensemble ID','Service','Service ID','SubChId','ETI Position','Bitrate (kbps)'])
            self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
            self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
            self.table.cellClicked.connect(self.table_selected)
            v.addWidget(self.table)
            self.text=QTextEdit();self.text.setReadOnly(True);v.addWidget(self.text)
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
        def run_analysis(self):
            self.go.setEnabled(False);self.text.setPlainText('Analyzing...')
            self.worker=Worker((self.path.text(),self.pos.value(),self.count.value(),self.output.text(),self.codec.currentText()))
            self.worker.done.connect(self.finished);self.worker.failed.connect(self.failed);self.worker.start()
        def finished(self,r):
            self.go.setEnabled(True);self.text.setPlainText(json.dumps(r,indent=2,default=str))
        def failed(self,error):self.go.setEnabled(True);self.text.setPlainText(error)
    app=QApplication(sys.argv);w=Window();w.show();sys.exit(app.exec())

if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('file',nargs='?');a.add_argument('--subchannel',type=int,default=0)
    a.add_argument('--frames',type=int,default=0);a.add_argument('--output-dir',default='reports')
    a.add_argument('--codec',choices=['auto','mp2','dabplus'],default='auto');args=a.parse_args()
    if args.file: print(json.dumps(analyze(args.file,args.subchannel,args.frames,args.output_dir,args.codec),indent=2,default=str))
    else: gui()
