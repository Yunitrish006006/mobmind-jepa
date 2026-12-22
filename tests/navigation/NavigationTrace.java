package nano;

import com.google.gson.Gson;
import java.io.IOException;
import java.io.UncheckedIOException;
import java.nio.file.Files;
import java.util.*;
import net.fabricmc.api.DedicatedServerModInitializer;
import net.fabricmc.fabric.api.command.v2.CommandRegistrationCallback;
import net.fabricmc.fabric.api.event.lifecycle.v1.ServerTickEvents;
import net.minecraft.core.BlockPos;
import net.minecraft.server.MinecraftServer;
import net.minecraft.world.entity.Mob;
import net.minecraft.world.entity.ai.goal.Goal;
import net.minecraft.world.level.pathfinder.Path;
import static net.minecraft.commands.Commands.literal;

// Loaded only in the disposable diagnostic lab. Keep the production JAR unmodified.
public final class NavigationTrace implements DedicatedServerModInitializer {
    private static final Map<Mob,Track> herd=new IdentityHashMap<>();
    public static Track get(Mob m){return herd.get(m);}
    public static final class Request {
        int tick, nodes, index, searches;
        boolean grounded, accepted, replay, home;
        Boolean allowed, reachable;
        double[] requested;
        int[] target, end;
    }
    public static final class Track {
        final String uuid;
        final boolean managed;
        final double x,z;
        final int start;
        int ticks, firstPass, following, contacts, airborne, searches, stopActive, stopIdle, completed;
        double distance, advance, maxAdvance, maxSide, lastX, lastZ;
        float health;
        List<Request> requests=new ArrayList<>();
        List<String> cancellations=new ArrayList<>();
        List<double[]> samples=new ArrayList<>();
        transient Request current;
        transient Path lastCompleted;
        public void finished(Mob m){
            var p=m.getNavigation().getPath();
            if(p!=null && p!=lastCompleted){completed++;lastCompleted=p;}
        }
        transient boolean replayed;
        transient Path protectedPath;
        int suppressed;
        double homeZ;
        Track(Mob mob){
            uuid=mob.getUUID().toString();
            managed=Nano.managed(mob);
            start=mob.tickCount;
            x=lastX=mob.getX();
            z=lastZ=mob.getZ();
            homeZ=z+(mob.entityTags().contains("clear_home")?14:22);
        }
        public void begin(Mob m,double x,double y,double z,double speed){
            current=new Request();
            current.tick=m.tickCount-start;
            current.grounded=m.onGround();
            current.requested=new double[]{x,y,z,speed};
            requests.add(current);
        }
        public void gate(boolean allowed){if(current!=null)current.allowed=allowed;}
        public void search(){searches++;if(current!=null)current.searches++;}
        public void issued(Mob mob,Path p,double speed){
            // Natural goals may supply an already-built Path directly.
            if(current==null){
                begin(mob,0,0,0,speed);
                current.requested=null;
            }
            if(p==null)return;
            current.nodes=p.getNodeCount();
            current.index=p.getNextNodeIndex();
            current.reachable=p.canReach();
            current.target=coords(p.getTarget());
            if(current.nodes>0)current.end=coords(p.getNodePos(current.nodes-1));
        }
        private static int[] coords(BlockPos p){return new int[]{p.getX(),p.getY(),p.getZ()};}
        public void result(boolean accepted){current.accepted=accepted;current=null;}
        public boolean stop(Mob m){
            if(m.getNavigation().isDone()){stopIdle++;return false;}
            String caller=StackWalker.getInstance().walk(frames->frames
                .dropWhile(f->!f.getMethodName().equals("stop") ||
                    !f.getClassName().endsWith("PathNavigation")).skip(1)
                .map(f->f.getClassName()+"."+f.getMethodName()).findFirst().orElse("unknown"));
            // Only in the keep arm: isolate the effect of Brain.move's
            // zero-speed stop on this exact replayed path, never other stops.
            if(protectedPath!=null && m.getNavigation().getPath()==protectedPath
                && caller.equals("nano.Brain.move")){
                suppressed++;
                return true;
            }
            stopActive++;
            cancellations.add((m.tickCount-start)+":"+caller);
            return false;
        }
        void sample(Mob m){
            int age=m.tickCount-start;
            if(age==ticks)return;
            if(age!=ticks+1)throw new IllegalStateException("Missing entity tick");
            ticks=age;
            double dx=m.getX()-x;
            advance=m.getZ()-z;
            distance+=Math.hypot(m.getX()-lastX,m.getZ()-lastZ);
            lastX=m.getX();lastZ=m.getZ();
            maxAdvance=Math.max(maxAdvance,advance);
            maxSide=Math.max(maxSide,Math.abs(dx));
            health=m.getHealth();
            if(m.horizontalCollision)contacts++;
            if(!m.onGround())airborne++;
            // Initial Z is pillar Z - 1.25. Latch when the rear clears its far face.
            if(firstPass==0 && m.getBoundingBox().minZ>=z+2.25)firstPass=age;
            var nav=m.getNavigation();
            if(!nav.isDone())following++;
            if(m.getUUID().getLeastSignificantBits()==1 && (m.getUUID().getMostSignificantBits()&0xffffffffL)==0)
                samples.add(new double[]{age,dx,m.getY(),advance,m.onGround()?1:0,m.horizontalCollision?1:0,
                    nav.getPath()==null?-1:nav.getPath().getNextNodeIndex()});
            if(m.entityTags().contains("landing") && !replayed && m.onGround() && !requests.isEmpty()){
                Request first=requests.getFirst();
                if(first.accepted || first.grounded || first.requested==null)return;
                // One diagnostic intervention only. Reissue the first rejected
                // request on landing, using exactly the original coordinates.
                replayed=true;
                double[] q=first.requested;
                nav.moveTo(q[0],q[1],q[2],q[3]);
                requests.getLast().replay=true;
                if(m.entityTags().contains("keep"))protectedPath=nav.getPath();
            }
        }
    }

    // Adult vanilla cows have no home goal. Supply only the destination and
    // priority; vanilla owns pathfinding, controls, physics and collisions.
    private static final class ReturnGoal extends Goal {
        private final Mob cow;
        private final Track row;
        private int next;
        ReturnGoal(Mob cow,Track row){
            this.cow=cow;this.row=row;
            setFlags(EnumSet.of(Flag.MOVE));
        }
        public boolean canUse(){return cow.getZ()<row.homeZ-1;}
        public boolean requiresUpdateEveryTick(){return true;}
        public void tick(){
            var nav=cow.getNavigation();
            if(nav.isDone() && cow.tickCount>=next){
                next=cow.tickCount+20;
                nav.moveTo(row.x,190,row.homeZ,Species.COW.speed/.16);
                row.requests.getLast().home=true;
            }
        }
    }

    private static int begin(MinecraftServer server){
        if(!herd.isEmpty())throw new IllegalStateException("Already tracing");
        for(var e:server.overworld().getAllEntities()){
            if(!(e instanceof Mob cow) || !cow.entityTags().contains("herd"))continue;
            Track row=new Track(cow);
            herd.put(cow,row);
            if(cow.entityTags().contains("home_goal"))
                ((Managed)cow).jepaActions().addGoal(1,new ReturnGoal(cow,row));
        }
        System.out.println("Trace started "+herd.size());
        return herd.size();
    }
    private static int end(){
        try{
            Files.writeString(java.nio.file.Path.of("trace.json"),new Gson().toJson(herd.values()));
        }catch(IOException ex){throw new UncheckedIOException(ex);}
        System.out.println("Trace saved "+herd.size());
        herd.clear();
        return 1;
    }
    public void onInitializeServer(){
        CommandRegistrationCallback.EVENT.register((d,ctx,env)->d.register(literal("navtrace")
            .requires(net.minecraft.commands.Commands.hasPermission(new net.minecraft.server.permissions.PermissionCheck.Require(
                net.minecraft.server.permissions.Permissions.COMMANDS_ADMIN)))
            .then(literal("begin").executes(c->begin(c.getSource().getServer())))
            .then(literal("end").executes(c->end()))));
        ServerTickEvents.END_SERVER_TICK.register(server->herd.forEach((mob,row)->row.sample(mob)));
    }
}
