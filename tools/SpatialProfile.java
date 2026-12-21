import java.io.IOException;
import java.nio.file.Path;
import jdk.jfr.consumer.RecordingFile;

// Emit counts only. Raw recordings can contain private environment information.
public final class SpatialProfile {
    public static void main(String[] args) throws IOException {
        if(args.length!=1)throw new IllegalArgumentException("Expected one JFR file");
        long cpu=0,vision=0,query=0,alloc=0,queryAlloc=0,buildAlloc=0,arrays=0,entries=0,gc=0;
        try(var recording=new RecordingFile(Path.of(args[0]))){
            while(recording.hasMoreEvents()){
                var event=recording.readEvent();
                String type=event.getEventType().getName();
                if(type.equals("jdk.GarbageCollection")){gc++;continue;}
                boolean execution=type.equals("jdk.ExecutionSample");
                if(!execution && !type.equals("jdk.ObjectAllocationSample"))continue;
                var thread=execution?event.getThread("sampledThread"):event.getThread();
                if(thread==null || !"Server thread".equals(thread.getJavaName()))continue;
                var trace=event.getStackTrace();
                if(trace==null)continue;
                boolean inVision=false,inQuery=false,inBuild=false;
                for(var frame:trace.getFrames()){
                    var method=frame.getMethod();
                    if(method==null)continue;
                    String owner=method.getType().getName();
                    if(owner.equals("nano.Vision") || owner.startsWith("nano.Vision$"))inVision=true;
                    if(owner.equals("nano.SpatialCache") || owner.startsWith("nano.SpatialCache$"))inQuery=true;
                    if(owner.equals("nano.SpatialCache$Entries") && method.getName().equals("candidates"))inBuild=true;
                }
                if(execution){
                    cpu++;
                    if(inVision)vision++;
                    if(inQuery)query++;
                }else{
                    alloc++;
                    if(inQuery)queryAlloc++;
                    if(inBuild){
                        buildAlloc++;
                        String name=event.getClass("objectClass").getName();
                        if(name.equals("[Lnet.minecraft.world.entity.Entity;"))arrays++;
                        if(name.equals("nano.SpatialCache$Entries$Entry"))entries++;
                    }
                }
            }
        }
        if(cpu==0 || alloc==0)throw new IllegalStateException("Missing server samples");
        System.out.printf("""
            {
              "server_execution_samples": %d,
              "vision_execution_samples": %d,
              "spatial_execution_samples": %d,
              "server_allocation_samples": %d,
              "spatial_allocation_samples": %d,
              "candidates_allocation_samples": %d,
              "candidates_entity_array_samples": %d,
              "candidates_entry_samples": %d,
              "jvm_gc_events": %d
            }
            """,cpu,vision,query,alloc,queryAlloc,buildAlloc,arrays,entries,gc);
    }
}
