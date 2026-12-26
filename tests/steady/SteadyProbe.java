package nano;

import com.google.gson.Gson;
import java.io.IOException;
import java.io.UncheckedIOException;
import java.lang.invoke.MethodHandles;
import java.lang.invoke.VarHandle;
import java.lang.management.GarbageCollectorMXBean;
import java.lang.management.ManagementFactory;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Arrays;
import java.util.Comparator;
import java.util.Map;
import net.fabricmc.api.DedicatedServerModInitializer;
import net.fabricmc.fabric.api.command.v2.CommandRegistrationCallback;
import net.fabricmc.fabric.api.event.Event;
import net.fabricmc.fabric.api.event.lifecycle.v1.ServerTickEvents;
import net.minecraft.commands.Commands;
import net.minecraft.resources.Identifier;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.permissions.PermissionCheck;
import net.minecraft.server.permissions.Permissions;

// Test-only entrypoint. All reads happen on the server thread. The end phase
// follows Nano's default-phase callback, including inference.end().
public final class SteadyProbe implements DedicatedServerModInitializer {
    private static Window window;
    private static long begin;
    private static boolean started;

    public static void startTick(){
        if(window!=null){
            begin=System.nanoTime();
            started=true;
        }
    }

    public void onInitializeServer(){
        var phase=Identifier.parse("steady_probe:after_nano");
        var event=ServerTickEvents.END_SERVER_TICK;
        event.addPhaseOrdering(Event.DEFAULT_PHASE,phase);
        event.register(phase,server->{
            if(started){
                started=false;
                if(window.sample(server,System.nanoTime())){
                    window.save();
                    window=null;
                    System.out.println("STEADY_PROBE_DONE");
                }
            }
        });
        CommandRegistrationCallback.EVENT.register((dispatcher,ctx,env)->dispatcher.register(
            Commands.literal("measure_steady")
                .requires(Commands.hasPermission(new PermissionCheck.Require(Permissions.COMMANDS_ADMIN)))
                .executes(c->{
                    if(window!=null)throw new IllegalStateException("Already measuring");
                    try{
                        window=new Window(Integer.getInteger("steady.seconds",600));
                    }catch(ReflectiveOperationException e){throw new IllegalStateException(e);}
                    System.out.println("STEADY_PROBE_READY");
                    return 1;
                })));
    }

    private static final class Minute {
        int start,end,inflight,pending_ai;
        long predictions,submitted,completed,applied,stale,rejected,failures,batches,normal,priority,deferred;
        final int[] decisions,max_wait,max_gap;
        Minute(int count){
            decisions=new int[count];
            max_wait=new int[count];
            max_gap=new int[count];
        }
        // Subtract baseline, add final counters. Queue depths are gauges.
        void read(Nano owner,int index,int sign){
            if(sign<0)start=index;else end=index;
            predictions+=sign*owner.infer.n;
            var worker=owner.inference;
            submitted+=sign*worker.submitted;
            completed+=sign*worker.completed;
            applied+=sign*worker.applied;
            stale+=sign*worker.stale;
            rejected+=sign*worker.rejected;
            failures+=sign*worker.failures;
            batches+=sign*worker.batches;
            inflight=worker.inflight();
            var scheduler=owner.scheduler;
            normal+=sign*scheduler.totalNormal;
            priority+=sign*scheduler.totalPriority;
            deferred+=sign*scheduler.totalBlocked;
            pending_ai=scheduler.waiting;
        }
    }

    private static final class Window {
        final int seconds;
        final String[] ids;
        final Minute[] minutes;
        long[] tick,game_time,end_ns,vanilla_ns,full_ns,probe_ns;
        long gc_count,gc_ms;
        long[] sched_before,sched_after;
        private final transient Nano owner;
        private final transient Actor[] actors;
        private final transient VarHandle decisionCount;
        private final transient int[] previous,lastDecision;
        private final transient GarbageCollectorMXBean[] gc;
        private transient int index,minute;

        Window(int seconds) throws ReflectiveOperationException {
            if(seconds<1 || seconds>3600)throw new IllegalArgumentException("Invalid duration");
            this.seconds=seconds;
            var lookup=MethodHandles.lookup();
            var nano=MethodHandles.privateLookupIn(Nano.class,lookup);
            owner=(Nano)nano.findStaticVarHandle(Nano.class,"instance",Nano.class).get();
            var managed=(Map<?,?>)nano.findVarHandle(Nano.class,"actors",Map.class).get(owner);
            decisionCount=MethodHandles.privateLookupIn(Brain.class,lookup)
                .findVarHandle(Brain.class,"decisions",int.class);
            actors=managed.values().toArray(Actor[]::new);
            Arrays.sort(actors,Comparator.comparing(a->a.entity.getUUID()));
            int n=actors.length;
            if(n!=1000)throw new IllegalStateException("Expected 1000 actors");
            ids=new String[n];
            for(int i=0;i<n;i++){
                Actor a=actors[i];
                if(a.brain.species!=Species.COW || !a.entity.entityTags().contains("bench"))
                    throw new IllegalStateException("Unexpected actor");
                ids[i]=a.entity.getUUID().toString();
            }
            previous=new int[n];
            lastDecision=new int[n];
            minutes=new Minute[(seconds+59)/60];
            Arrays.setAll(minutes,i->new Minute(n));
            int capacity=seconds*25+256;
            tick=new long[capacity];
            game_time=new long[capacity];
            end_ns=new long[capacity];
            vanilla_ns=new long[capacity];
            full_ns=new long[capacity];
            probe_ns=new long[capacity];
            gc=ManagementFactory.getGarbageCollectorMXBeans().toArray(GarbageCollectorMXBean[]::new);
            scheduler(); // warm the optional Linux read
            readGc(0);
        }

        private static long[] scheduler(){
            try{
                String[] fields=Files.readString(Path.of("/proc/thread-self/schedstat")).trim().split("\\s+");
                return new long[]{Long.parseLong(fields[0]),Long.parseLong(fields[1])};
            }catch(IOException | NumberFormatException e){return null;}
        }

        private void readGc(int sign){
            for(var bean:gc){
                gc_count+=sign*bean.getCollectionCount();
                gc_ms+=sign*bean.getCollectionTime();
            }
        }

        boolean sample(MinecraftServer server,long now){
            int i=index++;
            int number=server.getTickCount();
            tick[i]=number;
            game_time[i]=server.overworld().getGameTime();
            end_ns[i]=now;
            vanilla_ns[i]=server.getTickTimesNanos()[number%100];
            full_ns[i]=now-begin;
            Minute m=minutes[minute];
            if(i==0){
                sched_before=scheduler();
                readGc(-1);
                m.read(owner,0,-1);
            }
            // Gaps carry across minute boundaries, truncated only at baseline.
            // Include the unfinished wait up to the last tick of each window.
            for(int j=0;j<actors.length;j++){
                Actor actor=actors[j];
                int count=(int)decisionCount.get(actor.brain);
                if(i>0){
                    m.max_gap[j]=Math.max(m.max_gap[j],i-lastDecision[j]);
                    m.max_wait[j]=Math.max(m.max_wait[j],actor.ticket.waits);
                    if(count!=previous[j]){
                        m.decisions[j]+=count-previous[j];
                        lastDecision[j]=i;
                    }
                }
                previous[j]=count;
            }
            if(owner.population()!=actors.length)throw new IllegalStateException("Population changed");
            boolean done=now-end_ns[0]>=seconds*1_000_000_000L;
            if(done || now-end_ns[0]>=(minute+1)*60_000_000_000L){
                m.read(owner,i,1);
                if(done){
                    sched_after=scheduler();
                    readGc(1);
                }else minutes[++minute].read(owner,i,-1);
            }
            probe_ns[i]=System.nanoTime()-now;
            return done;
        }

        void save(){
            tick=Arrays.copyOf(tick,index);
            game_time=Arrays.copyOf(game_time,index);
            end_ns=Arrays.copyOf(end_ns,index);
            vanilla_ns=Arrays.copyOf(vanilla_ns,index);
            full_ns=Arrays.copyOf(full_ns,index);
            probe_ns=Arrays.copyOf(probe_ns,index);
            try(var out=Files.newBufferedWriter(Path.of("steady.json"))){
                new Gson().toJson(this,out);
            }catch(IOException e){throw new UncheckedIOException(e);}
        }
    }
}
