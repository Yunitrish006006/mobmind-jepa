package nano;

import com.google.gson.Gson;
import java.io.IOException;
import java.io.UncheckedIOException;
import java.lang.reflect.Field;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.*;
import net.fabricmc.api.DedicatedServerModInitializer;
import net.fabricmc.fabric.api.command.v2.CommandRegistrationCallback;
import net.fabricmc.fabric.api.event.lifecycle.v1.ServerTickEvents;
import net.minecraft.core.BlockPos;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.util.ProblemReporter;
import net.minecraft.world.entity.Mob;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.storage.TagValueInput;
import net.minecraft.world.level.storage.TagValueOutput;
import static net.minecraft.commands.Commands.literal;

/** Separate test mod. No production hooks, AI overrides or relationship writes. */
public final class HerdProbe implements DedicatedServerModInitializer {
    private static final Field instance = field(Nano.class, "instance");
    private static final Field actors = field(Nano.class, "actors");
    private static final Field cost = field(Nano.class, "aiNs");
    private static final Field goal = field(Brain.class, "goal");
    private static final Field decisions = field(Brain.class, "decisions");
    private static final Field contacts = field(Herd.Contacts.class, "cows");
    private static final Field jumps = field(Brain.class,"jumps");
    private static final Field direct = field(Brain.class,"directSightings");
    private static final Field group = field(Brain.class,"groupId");
    private static final Field senderField = field(Herd.class,"sender");
    private static final Field alerts = field(Herd.class,"alerts");
    private static Field field(Class<?> type, String name) {
        try {
            Field f = type.getDeclaredField(name);
            f.setAccessible(true);
            return f;
        } catch (ReflectiveOperationException e) { throw new ExceptionInInitializerError(e); }
    }
    private static Object get(Field f, Object owner) {
        try { return f.get(owner); }
        catch (IllegalAccessException e) { throw new IllegalStateException(e); }
    }
    private static Brain brain(Mob mob) {
        return ((Actor)((Map<?,?>)get(actors, get(instance,null))).get(mob)).brain;
    }
    private static final List<Lane> lanes = new ArrayList<>();
    private static final List<long[]> times = new ArrayList<>();
    private static int tick = -1;
    private static long started;
    private static final int RELEASE = 1391;
    private static final int END = 80;


    private record Start(UUID id, int temperament, double x, double y, double z, float yaw,
                         float pitch, int hunger, int fatigue, float hp, boolean ground, long random) {}
    private record Frame(int t, double x, double z, float hp, int scans, String goal, String damage,
                         int direct, int alerts, boolean published, int sender, int target, float yaw, double y, boolean ground, int jumps, int hunger, int fatigue) {}
    private static final class Lane {
        final String test;
        final int side, x, z, y;
        final transient ServerLevel level;
        final transient Mob[] mobs = new Mob[4];
        final transient float[] hp = new float[4];
        final List<Start> start = new ArrayList<>();
        final List<List<Frame>> frames = List.of(new ArrayList<>(), new ArrayList<>(), new ArrayList<>(), new ArrayList<>());
        final Map<Integer,Integer> contact = new TreeMap<>();
        int restored = -1;
        final List<Integer> visible = new ArrayList<>();
        boolean seesPeer, seesWolf, peerSeesWolf;
        int before, after, relayStrength;
        int[] preScans;
        final List<Integer> relayScan = new ArrayList<>();
        int relayDecision, relayBond;
        boolean incomingAtScan;
        final List<Integer> relayVisible = new ArrayList<>();
        Lane(ServerLevel level, int index, String test, int side) {
            this.level = level;
            this.test = test;
            this.side = side;
            x = index % 4 * 40 - 60;
            z = index % 16 / 4 * 40 - 60;
            y = index<16 ? 190 : 230;
            spawn(1, Species.COW);
            spawn(0, Species.COW);
            if(test.equals("relay")) spawn(3,Species.COW);
        }
        void spawn(int i, Species species) {
            Mob mob = species.spawn(level);
            String name = level.getSeed()+"/"+test+"/"+side+"/"+i;
            mob.setUUID(UUID.nameUUIDFromBytes(name.getBytes(StandardCharsets.UTF_8)));
            mob.setPersistenceRequired();
            mobs[i] = mob;
            pose(i, 0, i==3 && test.equals("relay") ? -2 : i*3, 0);
            if (!level.addFreshEntity(mob) || !Nano.managed(mob)) throw new IllegalStateException(name);
            mob.getRandom().setSeed(mob.getUUID().getLeastSignificantBits());
        }
        void pose(int i, double dx, double dz, float yaw) {
            Mob m = mobs[i];
            m.snapTo(x+.5+dx, y, z+.5+dz, yaw, 0);
            m.setYHeadRot(yaw);
            m.setYBodyRot(yaw);
            m.setDeltaMovement(0,-.08,0);
            m.setOnGround(true);
        }
        int strength() {
            Brain b = brain(mobs[0]);
            return b.social==null ? 0 : b.social.strength(mobs[1].getUUID(), level.getGameTime());
        }
        void reload() {
            Mob old = mobs[0];
            var output = TagValueOutput.createWithContext(ProblemReporter.DISCARDING, level.registryAccess());
            if (!old.save(output)) throw new IllegalStateException("NBT save failed");
            var tag = output.buildResult();
            old.discard();
            Mob fresh = Species.COW.spawn(level);
            fresh.load(TagValueInput.create(ProblemReporter.DISCARDING, level.registryAccess(), tag));
            if (!fresh.getUUID().equals(old.getUUID()) || !level.addFreshEntity(fresh))
                throw new IllegalStateException("NBT reload failed");
            mobs[0] = fresh;
            restored = strength();
        }
        void condition(int t) {
            boolean learning = !test.equals("stranger") && (!test.equals("forget") || t<115);
            pose(0, 0, 0, 0);
            pose(1, 0, learning ? 2 : 11, 180);
            if (mobs[3]!=null) pose(3,0,-2,0);
            if (t==RELEASE-21 && test.equals("reload")) reload();
        }
        void wall(int dx,int dz) {
            for (int h=y;h<=y+3;h++)
                level.setBlockAndUpdate(new BlockPos(x+side*dx,h,z+dz),Blocks.STONE.defaultBlockState());
        }
        void release() {
            pose(0,0,0,0);
            pose(1,0,3,-90*side);
            if (test.equals("choice") || test.equals("reload") || test.equals("forget")) {
                spawn(2, Species.COW);
                pose(1,side*3*Math.sqrt(3),3,180);
                pose(2,-side*2.5*Math.sqrt(3),2.5,180);
            } else if (!test.equals("safe")) {
                spawn(2, Species.WOLF);
                pose(2,side*2.5,3,90*side);
                wall(1,1);
                if (test.equals("blind")) wall(0,1);
                if (test.equals("fire")) {
                    for(int dx=-2;dx<=2;dx++)
                        level.setBlockAndUpdate(new BlockPos(x+dx,y-1,z+1),Blocks.CAMPFIRE.defaultBlockState());
                }
            }
            if(test.equals("chase")) {
                spawn(3, Species.WOLF);
                pose(3,side*3.5,0,90*side);
            } else if(mobs[3]!=null) {
                pose(3,0,-3,0);
                relayStrength = brain(mobs[3]).social==null?0:brain(mobs[3]).social.strength(mobs[0].getUUID(),level.getGameTime());
                observe(3,relayVisible);
            }
            observe(0,visible);
            finishSetup();
        }
        void observe(int index,List<Integer> contactsSeen) {
            var sight = new Vision.Sight();
            sight.contacts = new Herd.Contacts();
            if(!Vision.read(level,mobs[index],new float[Vision.OBS],Species.COW,sight,Species.COW.rays,null))
                throw new IllegalStateException("unloaded fixture");
            for(var peer:(Object[])get(contacts,sight.contacts))
                if(peer!=null) contactsSeen.add(local(((Mob)peer).getId()));
        }
        void finishSetup() {
            preScans = new int[mobs.length];
            seesPeer = mobs[0].hasLineOfSight(mobs[1]);
            if(mobs[2]!=null && Species.of(mobs[2])==Species.WOLF) {
                seesWolf = mobs[0].hasLineOfSight(mobs[2]);
                peerSeesWolf = mobs[1].hasLineOfSight(mobs[2]);
            }
            for(int i=0;i<mobs.length;i++) {
                Mob m = mobs[i];
                if(m==null) continue;
                preScans[i]=(int)get(decisions,brain(m));
                brain(m).setNeeds(Needs.FRESH);
                Needs n = Lineages.body(m);
                long random = m.getUUID().getMostSignificantBits();
                m.getRandom().setSeed(random);
                hp[i] = m.getHealth();
                start.add(new Start(m.getUUID(),brain(m).mind.temperament(),m.getX(),m.getY(),m.getZ(),
                    m.getYRot(),m.getXRot(),n.hunger(),n.fatigue(),hp[i],m.onGround(),random));
            }
            if (test.equals("pain"))
                mobs[0].hurtServer(level,mobs[0].damageSources().generic(),1);
        }
        int local(int id) {
            for(int i=0;i<mobs.length;i++) if(mobs[i]!=null && id==mobs[i].getId()) return i;
            return -1;
        }
        void sample(int t) {
            if(test.equals("relay") && relayDecision==0 && (int)get(decisions,brain(mobs[3]))>preScans[3]) {
                relayDecision=t;
                // The sender and receiver were inserted first. Sample the
                // third cow's scan while a cached escape is still actionable.
                observe(3,relayScan);
                Herd herd = brain(mobs[3]).social;
                relayBond = herd==null ? 0 : herd.strength(mobs[0].getUUID(),level.getGameTime());
                incomingAtScan = brain(mobs[0]).social!=null && brain(mobs[0]).social.received();
            }
            for(int i=0;i<mobs.length;i++) {
                Mob m = mobs[i];
                if(m==null || (m.isRemoved() && (test.equals("relay") || test.equals("pulse")) && i==2) || (!m.isAlive() && hp[i]==0)) continue;
                String damage = "";
                if(m.getHealth()<hp[i]) damage = Objects.requireNonNull(m.getLastDamageSource()).getMsgId();
                hp[i] = m.getHealth();
                Needs n = Lineages.body(m);
                Brain b = m.isAlive()?brain(m):null;
                Herd social = b==null ? null : b.social;
                int sender = social==null ? -1 : local((int)get(senderField,social));
                int target = b==null ? -1 : local((int)get(group,b));
                frames.get(i).add(new Frame(t,m.getX()-x-.5,m.getZ()-z-.5,hp[i], b==null?-1:(int)get(decisions,b),
                    b==null?"DEAD":get(goal,b).toString(),damage,b==null?0:(int)get(direct,b),
                    social==null?0:(int)get(alerts,social),social!=null && social.warning()!=null,sender,target,
                    m.getYRot(),m.getY()-y,m.onGround(),b==null?0:(int)get(jumps,b),n.hunger(),n.fatigue()));
            }
        }
    }
    private static int begin(ServerLevel level) {
        if (tick!=-1 || !level.players().isEmpty()) throw new IllegalStateException();
        for(String test:List.of("choice","reload","forget","safe","blind","stranger","pain","wolf","fire")){
            for(int side:List.of(-1,1)){
                if (side==1 && (test.equals("reload") || test.equals("forget"))) continue;
                lanes.add(new Lane(level, lanes.size(),test,side));
            }
        }
        lanes.add(new Lane(level,16,"relay",-1));
        lanes.add(new Lane(level,17,"relay",1));
        lanes.add(new Lane(level,18,"chase",-1));
        lanes.add(new Lane(level,19,"chase",1));
        lanes.add(new Lane(level,20,"pulse",-1));
        lanes.add(new Lane(level,21,"pulse",1));
        if(!Herd.MODE.name().equalsIgnoreCase(System.getProperty("jepa.social")))
            throw new IllegalStateException("social mode mismatch");
        tick=0;
        System.out.println("Herd ready");
        return lanes.size();
    }
    private static void save(ServerLevel level) {
        try {
            Files.writeString(Path.of("herd.json"),new Gson().toJson(Map.of(
                "seed",level.getSeed(),"mode",System.getProperty("jepa.social"),"lanes",lanes,
                "ns",times,"stats",((Nano)get(instance,null)).stats())));
            System.out.println("Herd saved");
        } catch(IOException e){throw new UncheckedIOException(e);}
    }
    public void onInitializeServer() {
        CommandRegistrationCallback.EVENT.register((d,ctx,env)->d.register(literal("herdprobe")
            .requires(net.minecraft.commands.Commands.hasPermission(new net.minecraft.server.permissions.PermissionCheck.Require(
                net.minecraft.server.permissions.Permissions.COMMANDS_ADMIN)))
            .executes(c->begin(c.getSource().getServer().overworld()))));
        ServerTickEvents.START_SERVER_TICK.register(server->{
            if(tick<0 || !server.tickRateManager().runsNormally())return;
            if(tick<RELEASE) for(Lane lane:lanes) lane.condition(tick);
            if(tick==RELEASE) for(Lane lane:lanes) lane.release();
            // Remove the single-view stimulus. Keep all three cows free.
            if(tick==RELEASE+1) for(Lane lane:lanes)
                if(lane.test.equals("relay")) lane.mobs[2].discard();
            if(tick==RELEASE+20) for(Lane lane:lanes)
                if(lane.test.equals("pulse")) lane.mobs[2].discard();
            started=System.nanoTime();
        });
        ServerTickEvents.END_SERVER_TICK.register(server->{
            if(tick<0 || !server.tickRateManager().runsNormally())return;
            var level=server.overworld();
            if(tick>=RELEASE-300) times.add(new long[]{(long)get(cost,get(instance,null)),System.nanoTime()-started});
            for(Lane lane:lanes){
                if (tick<RELEASE) {
                    int strength=lane.strength();
                    if (tick==0 || strength!=lane.before) lane.contact.put(tick,strength);
                    lane.before=strength;
                } else {
                    lane.sample(tick-RELEASE+1);
                    if(tick==RELEASE)lane.after=lane.strength();
                }
            }
            if(++tick==RELEASE+END) {
                tick=-2;
                save(level);
            }
        });
    }
}
