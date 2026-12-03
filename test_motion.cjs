const vm=require('node:vm');
const fs=require('node:fs');
const assert=require('node:assert/strict');
const html=fs.readFileSync('animated_mask_editor.html','utf8');
const js=html.split('<script>')[1].split('</script>')[0];
new vm.Script(js);
for(const obsolete of ['Select/Move</button>','id="rotation"','id="stencilMode"','addOpacityKeyframe']) {
    assert(!html.includes(obsolete),'Retired control is still present: '+obsolete);
}
for(const id of ['panel','cue','play','preview','manual','prev','next','reset','count','speed','mode','status']) {
    assert(html.includes('id="mp-'+id+'"'),'Motion control is missing: '+id);
}
const core=js.slice(js.indexOf('const zeroMotion'),js.indexOf('function motionValue'));
const {sampleTrack,smoothTrack}=vm.runInNewContext(core+';({sampleTrack,smoothTrack})');
for(const n of [500,1000]) {
 const raw=Array.from({length:n},(_,i)=>[i,i*.0001,Math.sin(i/50)*.02,i*.0002,i*2]);
 const copy=JSON.stringify(raw);
 const smooth=smoothTrack(raw,3);
 assert.equal(JSON.stringify(raw),copy);
 assert.equal(smooth.length,n);
 assert(sampleTrack(smooth,n-1)[3]>360);
}
console.log('Motion math passed on 500 and 1000 frames');
const motion = js.slice(js.indexOf('const mc = id'),js.indexOf('function setupMotion'));
vm.runInNewContext(`
const assert=assertion;
let currentFrame=0, visibleFrame=0, totalFrames=4, motionSession, hasUnsavedChanges;
let undoHistory=[], undoIndex=-1, isDrawingBezier=false, bezierPoints=[];
const preparedFps=24, hasPreparedVideo=true, videoWidth=100, videoHeight=100;
const tracks={}, originals={}, zeroMotion=[0,0,0,0], maskCanvas={style:{}};
const shape={id:'a',x:50,y:50,width:20,height:20,keyframes:[{frame:0},{frame:2}]};
const shapes=[shape], marks=[], timers=[], fields=new Map();
let selectedShape, sizeUpdate;
const interpolateShape=s=>s, motionCenter=s=>[s.x,s.y];
const motionValue=id=>motionSession?.id===id?motionSession.value:zeroMotion;
const sampleTrack=()=>zeroMotion.slice();
const isPointInShape=(s,x,y)=>Math.abs(x-s.x)<s.width/2 && Math.abs(y-s.y)<s.height/2;
const setTimeout=(callback,ms)=>timers.push({callback,ms});
const document={getElementById(id) {
    if(!fields.has(id)) fields.set(id,{value: id==='mp-count'?3:1,setAttribute(){}});
    return fields.get(id);
}};
const selectShape=id=>{selectedShape=shapes.find(s=>s.id===id);}, render=()=>{}, updateKeyframeTracks=()=>{};
const updateShapeKeyframe=(shape,frame,update)=>{sizeUpdate=update;};
const saveState=()=>{}, setActiveTool=()=>{}, centerView=()=>{}, updateShapeList=()=>{};
const cancelMaskPlacement=()=>{};
function rebuildMotionTracks(){
    for(const key of Object.keys(tracks)) delete tracks[key];
    Object.assign(tracks,originals);
}
const preloadFrame=()=>{}, loadVideoFrame=async (frame,before)=> {
    if(!before()) return false;
    visibleFrame=frame; marks.push(frame); return true;
};
`+motion+`
(async()=>{
  async function tick(ms) {
    const timer=timers.shift();
    assert(timer && Math.abs(timer.ms-ms)<1);
    timer.callback();
    for(let i=0;i<8;i++) await Promise.resolve();
  }
  const done=startMotion(true);
  assert.equal(mc('cue').textContent,'3');
  clickMotionMask(motionSession,[.1,.1]);
  assert.equal(motionSession.id,null);
  await tick(1000);
  assert.equal(mc('cue').textContent,'2');
  await tick(1000);
  assert.equal(mc('cue').textContent,'1');
  assert.equal(currentFrame,0);
  await tick(1000);
  assert(mc('cue').hidden);
  await tick(1000/24);
  assert.equal(currentFrame,1);
  clickMotionMask(motionSession,[.55,.50]);
  assert.equal(motionSession.id,'a');
  assert(Math.abs(motionSession.offset[0]-.05)<1e-10);
  assert.equal(motionSession.value[0],0);
  adjustMaskWithWheel({deltaY:-1},[.55,.50]);
  assert.equal(motionSession.value[2],.075);
  moveCapturedMask(motionSession,[.75,.65]);
  await tick(1000/24);
  assert.equal(currentFrame,2);
  assert(Math.abs(motionSession.samples.get(1)[1]-.2)<1e-10);
  clickMotionMask(motionSession,[.75,.65]);
  assert.equal(motionSession.offset,null);
  await tick(1000/24);
  await tick(1000/24);
  await done;
  assert.equal(currentFrame,3);
  assert.equal(motionSession,null);
  assert.equal(marks.join(','),'1,2,3');
  assert.equal(tracks.a.map(it=>it[0]).join(','),'1,2,3');
  assert.equal(mc('status').textContent,'Finished · playback complete');
  await startMotion(false);
  clickMotionMask(motionSession,[.5,.5]);
  assert.equal(motionSession.id,'a');
  moveCapturedMask(motionSession,[.6,.5]);
  releaseManualMask(motionSession);
  assert.equal(motionSession.offset,null);
  assert(Math.abs(motionSession.samples.get(3)[1]-.1)<1e-10);
  await advanceMotion(motionSession,2);
  assert.equal(currentFrame,2);
  stopMotion();
  await resetMaskMovement();
  assert.equal(currentFrame,0);
  assert.equal(visibleFrame,0);
  assert.equal(shapes.length,1);
  assert.equal(shape.keyframes.map(k=>k.frame).join(','),'0');
  assert.equal(Object.keys(tracks).length,0);
  shape.type='rectangle';
  adjustMaskWithWheel({deltaY:-1},[.5,.5]);
  assert(sizeUpdate.width>shape.width);
  const preview=startMotion(true,true);
  assert(mc('cue').hidden);
  clickMotionMask(motionSession,[.5,.5]);
  assert.equal(motionSession.id,null);
  for(let i=0;i<4;i++) await tick(1000/24);
  await preview;
  assert.equal(currentFrame,3);
  assert.equal(Object.keys(tracks).length,0);
})()
`,{assertion:assert}).then(()=>console.log('Play countdown, capture after start, movement, release and no repeat passed'),e=>{console.error(e);process.exitCode=1;});

const extension=fs.readFileSync('web/animated_mask_drawer.js','utf8');
const count=vm.runInNewContext(extension.slice(extension.indexOf('function savedShapeCount'),extension.indexOf('function decorateH3'))+';savedShapeCount');
assert.equal(count('{"shapes":[{"id":42}]}'),1);
assert.equal(count('{"shapes":[]}'),0);
assert.equal(count('invalid'),0);
const migrate=vm.runInNewContext(extension.slice(extension.indexOf('function migrateH3Config'),extension.indexOf('function addVideoUpload'))+';migrateH3Config');
const previous = {widgets_values:['H3',30,89,30,0,1280,720,'pad','ceil',4,true,'{}','old.mp4'],
                  properties:{h3MaskGrowSchema:1}};
assert.equal(JSON.stringify(migrate(previous).widgets_values),JSON.stringify([1,3,1280,720,'pad',4,true,'{}','old.mp4']));
assert.equal(migrate({...previous,properties:{}}).widgets_values[5],0);
const modern = {widgets_values:[1,3,1280,720,'pad',4,true,'{}','old.mp4'],properties:{h3LayoutVersion:2}};
const v3 = migrate(modern,true);
assert.equal(v3.properties.h3LayoutVersion,3);
assert.equal(JSON.stringify(v3.widgets_values),JSON.stringify([1,3,'Width x Height',1280,720,1,'pad',4,true,'{}','old.mp4']));
assert.equal(migrate(v3,true),v3);
const placeCode = js.slice(js.indexOf("let maskColor"),js.indexOf("function denormSize"));
const setup = placeCode.slice(0,placeCode.lastIndexOf("}")+1);
vm.runInNewContext(`
const assert=assertion;
let currentTool='select', shown=0, motionSession=null, hasPreparedVideo=true, isDrawingBezier=false;
const selectedShape={color:'#ff0000'}, shapes=[selectedShape];
const picker={value:'',showPicker(){shown++;}},hint={hidden:true};
const document={getElementById(id){return id==='maskColor'?picker:hint;}};
const statusMotion=()=>{}, finishBezier=()=>{}, setActiveTool=tool=>{currentTool=tool;};
`+setup+`
beginAddMask();
assert.equal(shown,1);
assert.equal(currentTool,'rectangle');
assert.equal(picker.value,'#0080ff');
assert.equal(hint.hidden,false);
assert.equal(selectedShape.color,'#ff0000');
cancelMaskPlacement();
assert.equal(hint.hidden,true);
`,{assertion:assert});
console.log('Legacy widget migration passed');
const qa=js.slice(js.indexOf('function commitMotion'),js.indexOf('async function startMotion'));
vm.runInNewContext(`
const assert=assertion;
let currentFrame=0,totalFrames=3,motionSession,hasUnsavedChanges;
let resolve, shouldPaint;
const tracks={}, originals={}, document={getElementById(){return {}}};
const rebuildMotionTracks=()=>Object.assign(tracks,originals);
const render=()=>{}, updateKeyframeTracks=()=>{}, statusMotion=()=>{};
const setMotionCue=()=>{}, setMotionButtons=()=>{};
function loadVideoFrame(frame, paint) {
    shouldPaint=paint;
    return new Promise(r=>resolve=()=>r(paint()));
}
`+qa+`
(async()=>{
  const s=motionSession={id:'a',auto:true,phase:'run',busy:false,samples:new Map(),value:[0,0,0,0]};
  for(let i=1;i<totalFrames;i++){
    const step=advanceMotion(s,i);
    assert.equal(currentFrame,i-1);
    assert.equal(s.samples.has(i-1),false);
    assert.equal(await advanceMotion(s,i),false);
    s.value[0]=i/10;
    resolve();
    assert.equal(await step,true);
    assert.equal(s.samples.get(i-1)[1],i/10);
    assert.equal(currentFrame,i);
  }
  await advanceMotion(s,totalFrames);
  assert.equal(motionSession,null);
  assert.equal(tracks.a.length,totalFrames);
  const t=motionSession={id:'b',phase:'run',busy:false,samples:new Map(),value:[0,0,0,0]};
  const step=advanceMotion(t,1);
  stopMotion();
  resolve();
  assert.equal(await step,false);
  assert.equal(currentFrame,2);
  assert.equal(tracks.b.length,1);
})()
`,{assertion:assert}).then(()=>console.log('Frame transition, stop and late response passed'),e=>{console.error(e);process.exitCode=1;});
