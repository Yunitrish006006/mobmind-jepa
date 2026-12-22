package nano;

import com.google.gson.Gson;
import java.io.IOException;
import java.io.UncheckedIOException;
import java.lang.invoke.MethodHandles;
import java.lang.invoke.VarHandle;
import java.lang.management.ManagementFactory;
import java.lang.management.ThreadMXBean;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.*;
import net.fabricmc.api.DedicatedServerModInitializer;
import net.fabricmc.fabric.api.command.v2.CommandRegistrationCallback;
import net.fabricmc.fabric.api.event.lifecycle.v1.ServerTickEvents;
import net.minecraft.server.MinecraftServer;
import net.minecraft.world.entity.Mob;
import net.minecraft.world.entity.ai.goal.Goal;
import static net.minecraft.commands.Commands.literal;

// Test-only observer. Measure CPU until first arrival or timeout; leave the AI
// running after arrival so that all populations stay identical for the full run.
public final class TaskProbe implements DedicatedServerModInitializer {
    private static final Map<Object,Trial> herd=new IdentityHashMap<>();
    private static final ThreadMXBean clock=ManagementFactory.getThreadMXBean();
    private static final VarHandle instance,actors,home,goal;
    static {
        try{
            var lookup=MethodHandles.privateLookupIn(Nano.class,MethodHandles.lookup());
            instance=lookup.findStaticVarHandle(Nano.class,"instance",Nano.class);
            actors=lookup.findVarHandle(Nano.class,"actors",Map.class);
            lookup=MethodHandles.privateLookupIn(Brain.class,MethodHandles.lookup());
            home=lookup.findVarHandle(Brain.class,"home",net.minecraft.world.phys.Vec3.class);
            goal=lookup.findVarHandle(Brain.class,"goal",Goals.Goal.class);
        }catch(ReflectiveOperationException e){throw new ExceptionInInitializerError(e);}
    }
    public static void before(Object mob){
        var trial=herd.get(mob);
        if(trial!=null && trial.arrival==0)trial.begin=clock.getCurrentThreadCpuTime();
    }
    public static void after(Object mob){
        var trial=herd.get(mob);
        if(trial!=null && trial.arrival==0){
            trial.cpu+=clock.getCurrentThreadCpuTime()-trial.begin;
            trial.steps++;
        }
    }

    private static final class Trial {
        final transient Mob cow;
        final transient Brain brain;
        final transient double x,z;
        final transient int start;
        transient double lastX,lastZ;
        transient long begin;
        final String uuid;
        int ticks,steps,near,arrival,returnTicks,firstReturn,firstExit;
        long cpu;
        // Survival scenes compute success from paired actors after the run.
        // Keep cumulative costs to truncate them at the same sampled tick.
        long[] cumulative;
        double path,closest;
        float health;
        String arrivalGoal;
        Trial(Mob cow,int length){
            this.cow=cow;
            uuid=cow.getUUID().toString();
            var actor=(Actor)((Map<?,?>)actors.get((Nano)instance.get())).get(cow);
            brain=actor==null?null:actor.brain;
            x=lastX=cow.getX();
            lastZ=cow.getZ();
            z=lastZ+length;
            closest=length;
            start=cow.tickCount;
            if(length==0)cumulative=new long[301];
            else if(brain!=null && ((net.minecraft.world.phys.Vec3)home.get(brain)).distanceToSqr(x,190,z)>.000001)
                throw new IllegalStateException("Home changed");
        }
        void sample(){
            int age=cow.tickCount-start;
            if(age==ticks)return;
            if(cumulative!=null){
                if(age>=cumulative.length)throw new IllegalStateException("Survival window exceeded");
                while(ticks<age)cumulative[++ticks]=cpu;
                return;
            }
            if(age!=ticks+1)throw new IllegalStateException("Nonconsecutive ticks");
            ticks=age;
            if(arrival>0)return;
            health=cow.getHealth();
            path+=Math.hypot(cow.getX()-lastX,cow.getZ()-lastZ);
            lastX=cow.getX();lastZ=cow.getZ();
            double d=Math.hypot(lastX-x,lastZ-z);
            closest=Math.min(closest,d);
            if(near==0 && d<=10)near=ticks;
            var current=brain==null?null:(Goals.Goal)goal.get(brain);
            if(current==Goals.Goal.RETURN){
                if(firstReturn==0)firstReturn=ticks;
                returnTicks++;
            }else if(firstReturn>0 && firstExit==0)firstExit=ticks;
            if(cow.distanceToSqr(x,190,z)<=1){
                arrival=ticks;
                arrivalGoal=current==null?"VANILLA":current.name();
            }
        }
    }
    private static final class HomeGoal extends Goal {
        private final Trial t;
        private int next;
        private final boolean exact;
        HomeGoal(Trial t){this.t=t;exact=t.cow.entityTags().contains("exact_home");setFlags(EnumSet.of(Flag.MOVE));}
        public boolean canUse(){return t.arrival==0;}
        public boolean requiresUpdateEveryTick(){return true;}
        public void tick(){
            var nav=t.cow.getNavigation();
            if(nav.isDone() && t.cow.tickCount>=next){
                next=t.cow.tickCount+20;
                if(exact)nav.moveTo(t.x,190,t.z,0,Species.COW.speed/.16);
                else nav.moveTo(t.x,190,t.z,Species.COW.speed/.16);
            }
        }
    }
    private static int begin(MinecraftServer server,int length){
        if(!herd.isEmpty() || !clock.isCurrentThreadCpuTimeSupported() || !clock.isThreadCpuTimeEnabled())
            throw new IllegalStateException("Unusable trial or CPU clock");
        for(var e:server.overworld().getAllEntities()){
            if(!(e instanceof Mob cow) || !cow.entityTags().contains(length==0?"survival_trial":"herd"))continue;
            Trial t=new Trial(cow,length);
            if(length>0 && t.brain==null)((Managed)cow).jepaActions().addGoal(1,new HomeGoal(t));
            herd.put(cow,t);
        }
        System.out.println("Completion started "+herd.size());
        return herd.size();
    }
    private static int end(){
        try{
            Files.writeString(Path.of("tasks.json"),new Gson().toJson(herd.values()));
        }catch(IOException ex){throw new UncheckedIOException(ex);}
        System.out.println("Completion saved "+herd.size());
        herd.clear();
        return 1;
    }
    public void onInitializeServer(){
        CommandRegistrationCallback.EVENT.register((d,ctx,env)->{
            var root=literal("completionprobe").requires(net.minecraft.commands.Commands.hasPermission(
                new net.minecraft.server.permissions.PermissionCheck.Require(net.minecraft.server.permissions.Permissions.COMMANDS_ADMIN)));
            for(int length:new int[]{0,14,22})root.then(literal("run"+length).executes(c->begin(c.getSource().getServer(),length)));
            d.register(root.then(literal("end").executes(c->end())));
        });
        ServerTickEvents.END_SERVER_TICK.register(server->{
            for(Trial t:herd.values())t.sample();
        });
    }
}
