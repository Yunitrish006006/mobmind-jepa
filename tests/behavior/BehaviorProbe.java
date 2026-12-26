package nano;

import com.google.gson.Gson;
import java.io.IOException;
import java.io.UncheckedIOException;
import java.lang.invoke.MethodHandles;
import java.lang.invoke.VarHandle;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.*;
import net.fabricmc.api.DedicatedServerModInitializer;
import net.fabricmc.fabric.api.command.v2.CommandRegistrationCallback;
import net.fabricmc.fabric.api.event.lifecycle.v1.ServerTickEvents;
import net.minecraft.server.MinecraftServer;
import net.minecraft.world.entity.Mob;
import net.minecraft.world.phys.Vec3;
import static net.minecraft.commands.Commands.literal;

// Compiled into a separate server-only test mod. No extra selector, movement
// commands or repeated needs resets. A null model selects the existing reflex.
public final class BehaviorProbe implements DedicatedServerModInitializer {
    private static final Map<Integer,Trial> trials=new TreeMap<>();
    private static Model saved;
    private static final VarHandle instance,actors,model;
    private static final VarHandle decisions,goal,seen,motion,foodSeen,eating,resting,hits,bites,changed;
    static {
        try {
            var n=MethodHandles.privateLookupIn(Nano.class,MethodHandles.lookup());
            instance=n.findStaticVarHandle(Nano.class,"instance",Nano.class);
            actors=n.findVarHandle(Nano.class,"actors",Map.class);
            model=n.findVarHandle(Nano.class,"model",Model.class);
            var b=MethodHandles.privateLookupIn(Brain.class,MethodHandles.lookup());
            goal=b.findVarHandle(Brain.class,"goal",Goals.Goal.class);
            decisions=b.findVarHandle(Brain.class,"decisions",int.class);
            seen=b.findVarHandle(Brain.class,"seen",String.class);
            motion=b.findVarHandle(Brain.class,"motion",String.class);
            foodSeen=b.findVarHandle(Brain.class,"foodSeen",boolean.class);
            eating=b.findVarHandle(Brain.class,"eatTicks",int.class);
            resting=b.findVarHandle(Brain.class,"restTicks",int.class);
            hits=b.findVarHandle(Brain.class,"hits",int.class);
            bites=b.findVarHandle(Brain.class,"bites",int.class);
            changed=b.findVarHandle(Brain.class,"changed",int.class);
        } catch(ReflectiveOperationException ex){throw new ExceptionInInitializerError(ex);}
    }
    private static Nano owner(){return (Nano)instance.get();}
    private record Rotation(float yaw,float pitch,Float fixtureYaw,Float fixturePitch) {}
    private record Sample(int tick,boolean ground,double x,double y,double z,float hp,int hunger,int fatigue,
                          int scans,Goals.Goal goal,String motion,String seen,boolean foodSeen,
                          int eating,int resting,int hits,int bites,int changed,boolean nativeSkill,
                          boolean unsafe,boolean managed,Destination.State route,
                          double targetShift,float targetHealth,boolean targetFrozen,Rotation rotation) {}
    private static final class Trial {
        final transient Mob mob,target;
        final transient Vec3 anchor;
        final transient Brain brain;
        final transient int start;
        final transient Destination route;
        final String species,id,lineage,other,otherId;
        final List<Sample> samples=new ArrayList<>();
        Trial(Mob subject,Mob fixture,int lane){
            mob=subject;target=fixture;
            var actor=(Actor)((Map<?,?>)actors.get(owner())).get(mob);
            brain=actor.brain;
            id=mob.getUUID().toString();species=brain.species.id();lineage=brain.mind.lineage();
            if(mob.isBaby() || mob.isNoAi() || !Nano.test(mob) || mob.getHealth()!=mob.getMaxHealth())
                throw new IllegalStateException("Invalid subject "+id);
            // A motionless summon can lose onGround for the first AI scan.
            // Apply one gravity step against the floor, with no horizontal input.
            if(!brain.species.flies())mob.setDeltaMovement(0,-.08,0);
            start=mob.tickCount;
            mob.getRandom().setSeed(((net.minecraft.server.level.ServerLevel)mob.level()).getSeed()+lane);
            if(target!=null){
                // Only disable the target after enrollment. The hunting code
                // requires a managed victim, even for a stationary target.
                if(!Nano.managed(target) || target.isBaby() || target.getHealth()!=target.getMaxHealth()
                    || target.distanceToSqr(mob.position().add(0,0,3))>1e-8
                    || (mob.entityTags().contains("hunt") && !mob.canAttack(target)))
                    throw new IllegalStateException("Invalid target "+id);
                target.setNoAi(true);
                anchor=target.position();
                other=Species.of(target).id();otherId=target.getUUID().toString();
            }else{anchor=null;other=otherId="";}
            route=mob.entityTags().contains("travel")?actor.assign(mob.position().add(0,0,7)):null;
            sample();
        }
        void sample(){
            int t=mob.tickCount-start;
            if(t<samples.size())return; // frozen command ticks
            if(t!=samples.size())throw new IllegalStateException("Skipped tick "+id);
            var body=Lineages.body(mob);
            samples.add(new Sample(t,mob.onGround(),mob.getX(),mob.getY(),mob.getZ(),mob.getHealth(),
                body.hunger(),body.fatigue(),(int)decisions.get(brain),(Goals.Goal)goal.get(brain),
                (String)motion.get(brain),(String)seen.get(brain),(boolean)foodSeen.get(brain),
                (int)eating.get(brain),(int)resting.get(brain),(int)hits.get(brain),(int)bites.get(brain),
                (int)changed.get(brain),brain.skills.active(),mob.isOnFire() || mob.isInWater()
                || mob.isInLava() || mob.getAirSupply()<0 || mob.getTarget()!=null,
                Nano.managed(mob),route==null?null:route.state,target==null?0:target.distanceToSqr(anchor),
                target==null?0:target.getHealth(),target==null || target.isNoAi() && Nano.managed(target),
                t==0?new Rotation(mob.getYRot(),mob.getXRot(),target==null?null:target.getYRot(),
                    target==null?null:target.getXRot()):null));
        }
    }
    private static int begin(MinecraftServer server,boolean rules){
        if(saved!=null || owner().model()==null || owner().collecting() || !server.getPlayerList().getPlayers().isEmpty())
            throw new IllegalStateException("Invalid benchmark state");
        var subjects=new TreeMap<Integer,Mob>();
        var targets=new TreeMap<Integer,Mob>();
        for(var entity:server.overworld().getAllEntities()){
            if(!(entity instanceof Mob mob) || !mob.isAlive())continue;
            var tags=mob.entityTags();
            if(!tags.contains("fixture") && !tags.contains("subject"))throw new IllegalStateException("Unexpected mob");
            int lane=Integer.parseInt(tags.stream().filter(s->s.startsWith("lane_")).findFirst().orElseThrow().substring(5));
            if((tags.contains("fixture")?targets:subjects).put(lane,mob)!=null)
                throw new IllegalStateException("Duplicate lane");
        }
        for(var e:subjects.entrySet()){
            int lane=e.getKey();
            trials.put(lane,new Trial(e.getValue(),targets.remove(lane),lane));
        }
        if(!targets.isEmpty())throw new IllegalStateException("Unpaired fixture");
        saved=owner().model();
        if(rules)model.set(owner(),null);
        System.out.println("Behavior started "+trials.size()+" "+(owner().model()==null?"rules":"model"));
        return trials.size();
    }
    private static int end(){
        if(saved==null)throw new IllegalStateException("No active run");
        try{
            Files.writeString(Path.of("behavior.json"),new Gson().toJson(trials));
            System.out.println("Behavior saved "+trials.size());
            return trials.size();
        }catch(IOException e){throw new UncheckedIOException(e);}
        finally{model.set(owner(),saved);saved=null;trials.clear();}
    }
    public void onInitializeServer(){
        CommandRegistrationCallback.EVENT.register((d,ctx,env)->{
            var cmd=literal("behaviorprobe").requires(net.minecraft.commands.Commands.hasPermission(
                new net.minecraft.server.permissions.PermissionCheck.Require(net.minecraft.server.permissions.Permissions.COMMANDS_ADMIN)));
            for(String name:List.of("rules","model"))
                cmd.then(literal(name).executes(c->begin(c.getSource().getServer(),name.equals("rules"))));
            d.register(cmd.then(literal("end").executes(c->end())));
        });
        ServerTickEvents.END_SERVER_TICK.register(server->{
            if(saved!=null)for(var t:trials.values())t.sample();
        });
    }
}
