package nano;

import com.google.gson.Gson;
import com.sun.management.ThreadMXBean;
import java.io.IOException;
import java.io.UncheckedIOException;
import java.lang.management.ManagementFactory;
import java.nio.file.Files;
import java.util.*;
import net.fabricmc.api.DedicatedServerModInitializer;
import net.fabricmc.fabric.api.event.lifecycle.v1.ServerTickEvents;
import net.fabricmc.fabric.api.command.v2.CommandRegistrationCallback;
import net.minecraft.commands.Commands;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.permissions.PermissionCheck;
import net.minecraft.server.permissions.Permissions;
import net.minecraft.tags.PoiTypeTags;
import net.minecraft.world.entity.Mob;
import net.minecraft.world.entity.ai.village.poi.PoiManager;
import net.minecraft.world.level.pathfinder.Path;

// Test mod only. Both variants run in the same frozen world on the server
// thread. Count CPU and allocations within each batch, excluding comparison.
public final class SearchProbe implements DedicatedServerModInitializer {
    private static final ThreadMXBean CPU=(ThreadMXBean)ManagementFactory.getThreadMXBean();
    private record Cost(long cpuNs,long bytes){}
    private record Pair(boolean optimizedFirst,Cost original,Cost optimized,int positives){}
    private static final class Batch {
        final boolean[] results;
        final Path[] paths;
        Batch(int n){results=new boolean[n];paths=new Path[n];}
        Cost measure(ServerLevel level,List<Mob> mobs,Terrain terrain,boolean optimized,boolean route){
            long start=CPU.getCurrentThreadCpuTime(),bytes=CPU.getCurrentThreadAllocatedBytes();
            for(int i=0;i<mobs.size();i++){
                Mob mob=mobs.get(i);
                if(route){
                    var nav=mob.getNavigation();
                    nav.stop();
                    double x=mob.getX(),y=mob.getY(),z=mob.getZ()+10;
                    results[i]=optimized?terrain.moveTo(mob,x,y,z,1,true):nav.moveTo(x,y,z,0,1);
                    paths[i]=nav.getPath();
                }else{
                    var pos=mob.blockPosition();
                    results[i]=optimized?Villages.nearby(level,pos):level.getPoiManager().find(
                        p->p.is(PoiTypeTags.VILLAGE),p->true,pos,32,PoiManager.Occupancy.ANY).isPresent();
                }
            }
            long used=CPU.getCurrentThreadAllocatedBytes()-bytes;
            return new Cost(CPU.getCurrentThreadCpuTime()-start,used);
        }
        int check(Batch other,boolean route){
            int positives=0;
            for(int i=0;i<results.length;i++){
                if(results[i]!=other.results[i])throw new IllegalStateException("Result mismatch "+i);
                if(results[i])positives++;
                if(!route)continue;
                var a=paths[i];var b=other.paths[i];
                if(a==null || b==null || a.canReach()!=b.canReach() || a.getNodeCount()!=b.getNodeCount())
                    throw new IllegalStateException("Route mismatch "+i);
                for(int j=0;j<a.getNodeCount();j++){
                    var n=a.getNode(j);var m=b.getNode(j);
                    if(n.x!=m.x || n.y!=m.y || n.z!=m.z || n.type!=m.type || n.costMalus!=m.costMalus)
                        throw new IllegalStateException("Node mismatch "+i+"/"+j);
                }
            }
            return positives;
        }
    }

    private int run(ServerLevel level){
        if(!CPU.isThreadCpuTimeEnabled() || !CPU.isThreadAllocatedMemoryEnabled() || PathMemo.VERIFY)
            throw new IllegalStateException("Invalid CPU measurement settings");
        var mobs=new ArrayList<Mob>();
        for(var e:level.getAllEntities())
            if(e instanceof Mob mob && mob.entityTags().contains("probe"))mobs.add(mob);
        mobs.sort(Comparator.comparingInt(Mob::getId));
        if(mobs.size()!=64)throw new IllegalStateException("Wrong population "+mobs.size());
        var terrain=new Terrain();
        terrain.search=true;
        var report=new LinkedHashMap<String,List<Pair>>();
        for(boolean route:new boolean[]{false,true}){
            var pairs=new ArrayList<Pair>();
            var a=new Batch(mobs.size());var b=new Batch(mobs.size());
            for(int i=-8;i<12;i++){
                boolean first=(i&1)!=0;
                var left=a.measure(level,mobs,terrain,first,route);
                var right=b.measure(level,mobs,terrain,!first,route);
                int positives=a.check(b,route);
                if(i>=0)pairs.add(new Pair(first,first?right:left,first?left:right,positives));
            }
            report.put(route?"path":"village",pairs);
        }
        try{
            Files.writeString(java.nio.file.Path.of("search.json"),new Gson().toJson(report));
        }catch(IOException e){throw new UncheckedIOException(e);}
        return 1;
    }

    private record Tick(long cpuNs,long bytes,long wallNs){}
    private final List<Tick> samples=new ArrayList<>(128);
    private boolean recording;
    private long time,cpu,allocated,wall;

    private int window(){
        if(recording){
            try{
                Files.writeString(java.nio.file.Path.of("window.json"),new Gson().toJson(samples));
            }catch(IOException e){throw new UncheckedIOException(e);}
        }
        samples.clear();
        recording=!recording;
        return 1;
    }

    public void onInitializeServer(){
        CommandRegistrationCallback.EVENT.register((d,ctx,env)->d.register(Commands.literal("measure_floor")
            .requires(Commands.hasPermission(new PermissionCheck.Require(Permissions.COMMANDS_ADMIN)))
            .executes(c->{
                var level=c.getSource().getServer().overworld();
                for(var entity:level.getAllEntities()){
                    if(entity instanceof Mob mob && mob.entityTags().contains("floor_probe")){
                        int count=FloorProbe.check(level,mob);
                        try{
                            Files.writeString(java.nio.file.Path.of("floor-count"),Integer.toString(count));
                        }catch(IOException e){throw new UncheckedIOException(e);}
                        return 1;
                    }
                }
                throw new IllegalStateException("missing floor probe");
            })));
        ServerTickEvents.START_SERVER_TICK.register(server->{
            if(!recording)return;
            time=server.overworld().getGameTime();
            wall=System.nanoTime();
            cpu=CPU.getCurrentThreadCpuTime();
            allocated=CPU.getCurrentThreadAllocatedBytes();
        });
        ServerTickEvents.END_SERVER_TICK.register(server->{
            if(recording && samples.size()<128 && server.overworld().getGameTime()!=time){
                samples.add(new Tick(CPU.getCurrentThreadCpuTime()-cpu,
                    CPU.getCurrentThreadAllocatedBytes()-allocated,System.nanoTime()-wall));
            }
        });
        CommandRegistrationCallback.EVENT.register((d,ctx,env)->d.register(Commands.literal("measure_window")
            .requires(Commands.hasPermission(new PermissionCheck.Require(Permissions.COMMANDS_ADMIN)))
            .executes(c->window())));
        CommandRegistrationCallback.EVENT.register((d,ctx,env)->d.register(Commands.literal("measure_search")
            .requires(Commands.hasPermission(new PermissionCheck.Require(Permissions.COMMANDS_ADMIN)))
            .executes(c->run(c.getSource().getServer().overworld()))));
    }
}
