package nano;

import java.io.*;
import java.nio.file.*;
import java.util.*;
import net.fabricmc.api.DedicatedServerModInitializer;
import net.fabricmc.fabric.api.command.v2.CommandRegistrationCallback;
import net.fabricmc.fabric.api.event.lifecycle.v1.*;
import net.fabricmc.fabric.api.event.player.*;
import net.minecraft.commands.CommandSourceStack;
import static net.minecraft.commands.Commands.literal;
import net.minecraft.network.chat.Component;
import net.minecraft.server.level.*;
import net.minecraft.server.permissions.Permissions;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.entity.*;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.entity.animal.Animal;
import net.fabricmc.fabric.api.entity.event.v1.ServerLivingEntityEvents;
import net.minecraft.commands.arguments.IntegerArgument;
import static net.minecraft.commands.Commands.argument;

public final class Nano implements DedicatedServerModInitializer {
    private static final Path DIR=Path.of("jepa");
    private final Map<LivingEntity,Actor> actors=new IdentityHashMap<>();
    private Experience recorder;
    private boolean collect;
    static Nano instance;
    private Settings settings;
    final Ecology ecology=new Ecology();
    final Migration.Budget migrationBudget=new Migration.Budget();
    private final Census census=new Census();
    Brain brain(Mob mob){
        Actor actor=actors.get(mob);
        return actor==null?null:actor.brain;
    }
    public static void inherit(Animal first,Animal second,AgeableMob child){
        if(!Ecology.ENABLED || instance==null)return;
        if(child==null){Nests.vanilla(first,second);return;}
        Census.mark(child,Census.Event.BIRTH);
        if(!(child instanceof Animal young))return;
        Brain a=instance.brain(first),b=instance.brain(second);
        if(a==null || b==null)return;
        if(Species.of(child)==Species.MULE &&
            (a.species==Species.HORSE && b.species==Species.DONKEY || a.species==Species.DONKEY && b.species==Species.HORSE)){
            Lineages.inherit(child,a.mind.asSpecies("mule"),b.mind.asSpecies("mule"));
            instance.ecology.nativeYoung.add(young);
        }else if(a.species==b.species && Species.of(child)==a.species){
            Lineages.inherit(child,a.mind,b.mind);
            instance.ecology.nativeYoung.add(young);
        }
    }
    private long deaths,queued,reborn;
    long socialObservations,socialBonds,socialAlarms;
    Social.Warning warning(LivingEntity visible){
        var actor=actors.get(visible);
        return actor==null || actor.brain.social==null?null:actor.brain.social.warning();
    }
    private final Map<LivingEntity,Actor> players=new IdentityHashMap<>();
    SpatialCache spatial;
    public static SpatialCache spatialQueries(net.minecraft.world.level.EntityGetter level){
        if(!(level instanceof ServerLevel server) || !server.getServer().isSameThread())return null;
        return instance==null?null:instance.spatial;
    }
    Terrain terrain;
    private FlatFloor floor;
    static FlatFloor floor(){return instance==null?null:instance.floor;}
    final Scheduler scheduler=new Scheduler();
    // Server-only scratch for assembling observations and synchronous decisions.
    final Planner.Input input=new Planner.Input();
    final Planner planner=new Planner();
    final Timer total=new Timer(),infer=new Timer();
    final Inference inference=new Inference(infer::add);
    private final Timer aiTick=new Timer();
    private long aiNs;
    private final int[] tiers=new int[3],lastTiers=new int[3];
    Scheduler.Profile profile(){return settings.profile();}
    static boolean fastSearch(){return instance!=null && instance.terrain.search;}
    int population(){return actors.size();}
    private Actor detach(LivingEntity entity){
        Actor a=actors.remove(entity);
        if(a!=null){scheduler.cancel(a.ticket);a.reset(this);}
        return a;
    }
    static boolean test(Mob mob){return mob.entityTags().contains("jepa_nano");}
    public static boolean managed(LivingEntity e){return instance!=null && e instanceof Mob && instance.actors.containsKey(e);}
    public static boolean drive(Mob mob) {
        if(instance==null)return false;
        Actor a=instance.actors.get(mob);
        if(a==null || !mob.isAlive())return false;
        long start=System.nanoTime();
        if(Tour.ENABLED)Tour.request(a.brain);
        if(a.brain.fauna!=null){
            boolean owns=a.tickFauna(instance);
            instance.aiNs+=System.nanoTime()-start;
            instance.tiers[a.tier.ordinal()]++;
            if(!owns)return false;
            mob.setNoActionTime(mob.getNoActionTime()+1);
            return true;
        }
        mob.setNoActionTime(mob.getNoActionTime()+1);
        mob.getSensing().tick();
        if(!mob.isPassenger() && (!mob.isSleeping() || a.brain.species==Species.VILLAGER))a.tick(instance);
        else {instance.scheduler.cancel(a.ticket);a.reset(instance);}
        instance.tiers[a.tier.ordinal()]++;
        instance.aiNs+=System.nanoTime()-start;
        return true;
    }
    private void reconcile(Mob mob,boolean fresh) {
        Species type=Species.of(mob);
        if(type==null || !mob.isAlive() || type.extended() && !Ecology.ENABLED)return;
        boolean manual=test(mob);
        if(manual && mob.isNoAi())mob.setNoAi(false); // migrate v0.2 test villagers
        if(!manual && (!settings.enabled(type) || mob.isNoAi())) {
            Actor old=detach(mob);
            if(old!=null)old.brain.release();
        } else if(!actors.containsKey(mob)){
            boolean preseeded=Lineages.hasMind(mob);
            Mind mind=Lineages.join(mob,type,fresh);
            ((Managed)mob).jepaStopGoals();
            mob.getNavigation().stop();mob.setTarget(null);
            Actor actor=new Actor(mob,mind);
            actor.brain.memoryMode(settings.memory());
            actors.put(mob,actor);
            if(fresh && !preseeded && mind.life()>1){
                reborn++;
                if(Ecology.ENABLED)census.reborn(mob);
            }
        }
    }
    Settings settings(){return settings;}
    int[] managedCounts(){
        int[] counts=new int[Species.values().length];
        for(Actor actor:actors.values())counts[actor.brain.species.ordinal()]++;
        return counts;
    }
    private int configure(CommandSourceStack src,Settings setting){
        return applySettings(src,setting) ? command(src,"rebirth") : 0;
    }
    boolean applySettings(CommandSourceStack src,Settings setting){
        try{setting.write();}catch(IOException e){src.sendFailure(Component.literal(e.toString()));return false;}
        if(settings.mode()!=setting.mode())
            for(Actor a:actors.values())a.brain.cancelPlan();
        settings=setting;
        for(var world:src.getServer().getAllLevels())for(var e:world.getAllEntities())
            if(e instanceof Mob m)reconcile(m,false);
        return true;
    }
    private int memory(CommandSourceStack src,Places.Mode mode){
        if(collect){
            src.sendFailure(Component.literal("[JEPA] stop NPC collection before switching memory"));
            return 0;
        }
        if(mode!=settings.memory()){
            Settings next=settings.memory(mode);
            try{next.write();}catch(IOException e){src.sendFailure(Component.literal(e.toString()));return 0;}
            settings=next;
            for(Actor a:actors.values())if(a.brain.species.remembers()){
                scheduler.cancel(a.ticket);
                a.reset(this);
                a.brain.memoryMode(mode);
            }
        }
        return command(src,"memory");
    }
    private int performance(CommandSourceStack src,Settings next){
        try{next.write();}catch(IOException e){src.sendFailure(Component.literal(e.toString()));return 0;}
        if(settings.profile()!=next.profile() || settings.budget()!=next.budget()
            || settings.poolSize()!=next.poolSize() || settings.limit()!=next.limit()){
            inference.configure(next.poolSize(),next.limit());
            for(Actor a:actors.values()){
                scheduler.cancel(a.ticket);
                if(!collect)a.reset(this);
            }
            scheduler.peakNormal=scheduler.maxWait=0;
        }
        settings=next;
        return command(src,"performance");
    }
    private Model model;
    private long recorded,dropped;

    static class Timer {
        final long[] history=new long[2048];
        long n;
        void add(long ns){history[(int)(n++%history.length)]=ns;}
        double p95(){
            if(n==0)return 0;
            var sample=Arrays.copyOf(history,(int)Math.min(n,history.length));
            Arrays.sort(sample);return sample[(int)Math.ceil(sample.length*.95)-1]/1e6;
        }
    }
    private void nativeHit(LivingEntity victim,net.minecraft.world.damagesource.DamageSource source){
        if(source.getDirectEntity() instanceof Mob attacker && attacker==source.getEntity()){
            Actor a=actors.get(attacker);
            if(a!=null)a.brain.nativeHit(this,victim);
        }
    }
    private InteractionResult mark(Player p,int code) {
        Actor a=players.get(p);if(a!=null)a.event(code);
        return InteractionResult.PASS;
    }
    public void onInitializeServer() {
        Lineages.init();
        Pasture.init();
        Prey.init();
        Nests.init();
        Aquatic.init();
        Tour.init();
        Hud.init();
        ServerLifecycleEvents.SERVER_STARTING.register(server->{
            instance=this;
            spatial=SpatialCache.configured();
            terrain=new Terrain();
            floor=FlatFloor.configured();
            try{settings=Settings.read();}
            catch(Exception e){
                settings=new Settings(Settings.Mode.TEST,Set.of(),0);
                System.err.println("[JEPA] settings invalid, using TEST: "+e);
            }
            inference.configure(settings.poolSize(),settings.limit());
        });
        AttackBlockCallback.EVENT.register((p,w,h,b,d)->mark(p,9));
        AttackEntityCallback.EVENT.register((p,w,h,e,r)->mark(p,10));
        UseItemCallback.EVENT.register((p,w,h)->mark(p,11));
        UseBlockCallback.EVENT.register((p,w,h,b)->mark(p,12));
        UseEntityCallback.EVENT.register((p,w,h,e,r)->mark(p,13));
        CommandRegistrationCallback.EVENT.register((d,ctx,env)->{
            var root=literal("jepa");
            for(String name:List.of("spawn","clear","look","stats","inspect","ecology","needs","memory","performance","mode","rebirth","reload","rollback","collect","record")) {
                var node=literal(name);
                if(!name.equals("record"))node.requires(net.minecraft.commands.Commands.hasPermission(new net.minecraft.server.permissions.PermissionCheck.Require(Permissions.COMMANDS_ADMIN)));
                if(name.equals("record") || name.equals("collect")) {
                    for(String arg:name.equals("record")?List.of("on","off"):List.of("start","stop"))
                        node.then(literal(arg).executes(c->command(c.getSource(),name+" "+arg)));
                } else if(name.equals("needs")){
                    node.then(argument("hunger",IntegerArgument.integer(0,100))
                        .then(argument("fatigue",IntegerArgument.integer(0,100)).executes(c->{
                            var src=c.getSource();
                            Actor a=actors.get(src.getEntity());
                            if(a==null || a.player){
                                src.sendFailure(Component.literal("[JEPA] execute as a managed mob"));return 0;
                            }
                            a.brain.cancelPlan();
                            a.brain.overrideNeeds(Needs.percent(IntegerArgument.getInteger(c,"hunger"),
                                IntegerArgument.getInteger(c,"fatigue")));
                            return command(src,"inspect");
                        })));
                } else node.executes(c->command(c.getSource(),name));
                if(name.equals("ecology")){
                    node.then(literal("deaths").executes(c->{
                        c.getSource().sendSuccess(()->Component.literal(ecology.mortality()),false);
                        return 1;
                    }));
                    var stock=literal("stock");
                    for(Species kind:Species.values())
                        stock.then(literal(kind.id()).then(argument("radius",IntegerArgument.integer(0,16))
                            .executes(c->Ecology.stock(c.getSource(),kind,IntegerArgument.getInteger(c,"radius")))));
                    node.then(stock);
                    var region=literal("region");
                    for(Species kind:Species.values())
                        region.then(literal(kind.id()).executes(c->census.report(c.getSource(),kind)));
                    node.then(region);
                }
                if(name.equals("memory"))for(Places.Mode mode:Places.Mode.values())
                    node.then(literal(mode.name().toLowerCase(Locale.ROOT))
                        .executes(c->memory(c.getSource(),mode)));
                if(name.equals("spawn")) for(Species kind:Species.values())
                    node.then(literal(kind.id()).executes(c->command(c.getSource(),name,kind)));
                if(name.equals("performance")){
                    var cache=literal("spatial").executes(c->command(c.getSource(),"performance"));
                    for(String mode:List.of("off","on","verify")){
                        cache.then(literal(mode).executes(c->{
                            if(!spatial.select(mode)){
                                c.getSource().sendFailure(Component.literal("[JEPA] spatial cache disabled after mismatch until restart"));
                                return 0;
                            }
                            return command(c.getSource(),"performance");
                        }));
                    }
                    node.then(cache);
                    var navigation=literal("navigation").executes(c->command(c.getSource(),"performance"));
                    for(String mode:List.of("off","on")){
                        navigation.then(literal(mode).executes(c->{
                            terrain.select(mode.equals("on"));
                            if(!terrain.enabled)for(Actor a:actors.values())a.brain.stopSteering(terrain);
                            return command(c.getSource(),"performance");
                        }));
                    }
                    node.then(navigation);
                    var search=literal("search").executes(c->command(c.getSource(),"performance"));
                    for(String mode:List.of("off","on")){
                        search.then(literal(mode).executes(c->{
                            terrain.search=mode.equals("on");
                            return command(c.getSource(),"performance");
                        }));
                    }
                    node.then(search);
                    var step=literal("floor").executes(c->command(c.getSource(),"performance"));
                    for(String mode:List.of("auto","off","on","verify")){
                        step.then(literal(mode).executes(c->{
                            if(!floor.select(mode)){
                                c.getSource().sendFailure(Component.literal("[JEPA] flat floor disabled after mismatch until restart"));
                                return 0;
                            }
                            return command(c.getSource(),"performance");
                        }));
                    }
                    node.then(step);
                    for(String toggle:List.of("support","contact")){
                        var control=literal(toggle).executes(c->command(c.getSource(),"performance"));
                        for(String option:List.of("on","off")){
                            control.then(literal(option).executes(c->{
                                if(toggle.equals("support"))floor.support.enabled=option.equals("on");
                                else floor.contact.enabled=option.equals("on");
                                return command(c.getSource(),"performance");
                            }));
                        }
                        node.then(control);
                    }
                    node.then(literal("workers")
                        .then(literal("auto").executes(c->performance(c.getSource(),settings.pool(null,settings.limit()))))
                        .then(argument("count",IntegerArgument.integer(0,Inference.MAX_WORKERS)).executes(c->
                            performance(c.getSource(),settings.pool(IntegerArgument.getInteger(c,"count"),settings.limit())))));
                    node.then(literal("limit").then(argument("max",IntegerArgument.integer(1,Inference.MAX_LIMIT))
                        .executes(c->performance(c.getSource(),settings.pool(settings.workers(),IntegerArgument.getInteger(c,"max"))))));
                    for(Scheduler.Profile profile:Scheduler.Profile.values())
                        node.then(literal(profile.name().toLowerCase(Locale.ROOT)).executes(c->
                            performance(c.getSource(),settings.performance(profile,settings.budget()))));
                    node.then(literal("budget").then(argument("limit",IntegerArgument.integer(1,Scheduler.MAX_BUDGET))
                        .executes(c->performance(c.getSource(),settings.performance(settings.profile(),
                            IntegerArgument.getInteger(c,"limit"))))));
                }
                if(name.equals("mode"))for(Settings.Mode m:Settings.Mode.values())
                    node.then(literal(m.name().toLowerCase(Locale.ROOT)).executes(c->configure(c.getSource(),settings.mode(m))));
                if(name.equals("rebirth"))node.then(literal("chance").then(argument("percent",IntegerArgument.integer(0,100))
                    .executes(c->configure(c.getSource(),settings.chance(IntegerArgument.getInteger(c,"percent"))))));
                root.then(node);
            }
            Hud.commands(root);
            d.register(root);
        });
        ServerEntityEvents.ENTITY_LOAD.register((e,level)->{
            if(Ecology.ENABLED && e instanceof AgeableMob young && ecology.nativeYoung.remove(young))ecology.nativeBirths++;
            if(e instanceof Mob bot){
                boolean fresh=((Managed)bot).jepaTakeNew();
                if(Ecology.ENABLED)census.load(bot,fresh);
                reconcile(bot,fresh);
            }
        });
        ServerEntityEvents.ENTITY_UNLOAD.register((e,level)->{
            if(e instanceof Mob mob){
                if(Ecology.ENABLED)census.leave(mob,false);
                detach(mob);
            }
            if(e instanceof ServerPlayer player){Hud.clear(player);players.remove(e);}
        });
        if(Ecology.ENABLED)ServerLivingEntityEvents.ALLOW_DAMAGE.register((victim,source,amount)->{
            if(amount>0 && source.getDirectEntity() instanceof Mob mob && source.getEntity()==mob){
                var attacker=brain(mob);
                if(attacker!=null)attacker.combat().preview(attacker,victim);
            }
            return true;
        });
        ServerLivingEntityEvents.AFTER_DAMAGE.register((e,source,base,taken,blocked)->{
            if(e.isAlive() && !blocked && taken>0)nativeHit(e,source);
            Actor a=actors.get(e);
            if(a!=null && !a.player && e.isAlive())a.brain.sensePain(source.getMsgId());
        });
        ServerLivingEntityEvents.AFTER_DEATH.register((e,source)->{
            if(!(e instanceof Mob converted && Transitions.converted(converted)))nativeHit(e,source);
            if(!(e instanceof Mob bot))return;
            if(Ecology.ENABLED)census.leave(bot,true);
            var a=detach(bot);
            if(a==null || Transitions.converted(bot))return;
            deaths++;
            if(Ecology.ENABLED)ecology.death(a.brain,source);
            a.brain.injury(source.getMsgId());
            if(!Transitions.splits(bot) && Lineages.offer((ServerLevel)bot.level(),a.brain.mind,settings.chance()))queued++;
        });
        Nether.init();
        ServerLifecycleEvents.SERVER_STARTED.register(s->{
            try {
                Files.createDirectories(DIR);
                if(Files.exists(DIR.resolve("active.bin"))) model=new Model(DIR.resolve("active.bin"));
            } catch(IOException e){System.err.println("[JEPA] capture only: "+e);}
        });
        ServerTickEvents.START_SERVER_TICK.register(s->{
            long begin=System.nanoTime();
            inference.begin();
            scheduler.begin(settings.budget());
            aiNs=System.nanoTime()-begin;Arrays.fill(tiers,0);
        });
        ServerTickEvents.END_SERVER_TICK.register(s->{
            long begin=System.nanoTime();
            spatial.clear();
            inference.end();
            if(Ecology.ENABLED){
                ecology.finish(this,s.overworld().getGameTime());
                census.tick();
            }
            aiNs+=System.nanoTime()-begin;
            if(tiers[0]+tiers[1]+tiers[2]>0){
                aiTick.add(aiNs);
                System.arraycopy(tiers,0,lastTiers,0,tiers.length);
            }
            if(recorder==null)return;
            var it=players.values().iterator();
            while(it.hasNext()){
                Actor a=it.next();
                if(!a.entity.isAlive() || a.entity.isRemoved()
                    || (a.entity instanceof ServerPlayer p && s.getPlayerList().getPlayer(p.getUUID())!=p)) {
                    it.remove();continue;
                }
                a.tick(this);
            }
            if(!collect && recorder!=null && !hasPlayers()) stopRecording();
        });
        ServerLifecycleEvents.SERVER_STOPPING.register(s->{spatial.clear();inference.close();stopRecording();});
        ServerLifecycleEvents.SERVER_STOPPED.register(s->{instance=null;actors.clear();players.clear();census.clear();});
    }
    boolean hasPlayers(){return !players.isEmpty();}
    Model model(){return model;}
    boolean collecting(){return collect;}
    void sample(Actor a,ServerLevel level) {
        if(recorder!=null && (a.player || collect)) recorder.push(a.player?1:a.brain.species.source,level.getSeed(),a.obs,a.action,a.next);
    }
    private void startRecording() throws IOException {
        if(recorder==null) recorder=new Experience(DIR.resolve("data"));
    }
    private void stopRecording() {
        if(recorder==null)return;
        try{recorder.close();}catch(IOException e){System.err.println("[JEPA] "+e);}
        recorded+=recorder.written.get();dropped+=recorder.dropped;recorder=null;
    }
    private void clearBots() {
        for(Actor a:List.copyOf(actors.values()))if(!a.player && test(a.brain.bot)){
            detach(a.entity);
            Census.mark(a.entity,Census.Event.REMOVED);
            a.entity.discard();
        }
    }
    private void install(boolean rollback) throws IOException {
        Path active=DIR.resolve("active.bin"),previous=DIR.resolve("previous.bin");
        Path source=rollback?previous:DIR.resolve("approved.bin");
        Path temp=DIR.resolve("pending.tmp");
        Files.copy(source,temp,StandardCopyOption.REPLACE_EXISTING);
        var candidate=new Model(temp);
        if(model!=null && model.version==candidate.version)throw new IOException("model already loaded");
        if(model!=null) {
            var backup=DIR.resolve("backup.tmp");
            Files.copy(active,backup,StandardCopyOption.REPLACE_EXISTING);
            Files.move(backup,previous,StandardCopyOption.REPLACE_EXISTING,StandardCopyOption.ATOMIC_MOVE);
        }
        Files.move(temp,active,StandardCopyOption.REPLACE_EXISTING,StandardCopyOption.ATOMIC_MOVE);
        model=candidate;
        for(Actor a:actors.values())a.brain.cancelPlan();
    }
    String stats() {
        return String.format(Locale.ROOT,"actors=%d rows=%d dropped=%d model=%s predictions=%d infer_p95=%.4fms total_p95=%.4fms",
            actors.size()+players.size(),recorded+(recorder==null?0:recorder.written.get()),dropped+(recorder==null?0:recorder.dropped),
            model==null?"capture-only":model.version+(model.scored?"/planner":"/legacy"),infer.n,infer.p95(),total.p95())+" "+performanceStats();
    }
    private String performanceStats(){
        return String.format(Locale.ROOT,
            "profile=%s budget=%d near=%d mid=%d far=%d pending_ai=%d normal=%d priority=%d deferred=%d peak_normal=%d max_wait=%d ai_tick_p95=%.4fms",
            profile(),settings.budget(),lastTiers[0],lastTiers[1],lastTiers[2],scheduler.waiting,
            scheduler.totalNormal,scheduler.totalPriority,scheduler.totalBlocked,scheduler.peakNormal,
            scheduler.maxWait,aiTick.p95())+" "+inference.stats()+spatial.stats()+terrain.stats()+floor.stats()
            +" food_search="+(FoodSearch.ENABLED?"on":"off")+" wolf_skills="+(WolfChoice.ENABLED?"on":"off")
            +" hunt_search="+(HuntSearch.ENABLED?"on":"off")
            +" social="+Herd.MODE.name().toLowerCase(Locale.ROOT)+" social_observations="+socialObservations
            +" social_bonds="+socialBonds+" social_alarms="+socialAlarms;
    }
    private int command(CommandSourceStack s,String cmd) {
        return command(s,cmd,Species.VILLAGER);
    }
    private int command(CommandSourceStack s,String cmd,Species kind) {
        try {
            switch(cmd) {
                case "ecology" -> {
                    String message="[JEPA] ecology="+(Ecology.ENABLED?"on":"off")+" births="+ecology.births
                        +" deaths="+deaths+" reborn="+reborn+" food_used="+ecology.foodUsed+" living="+actors.size()
                        +" native_births="+ecology.nativeBirths;
                    s.sendSuccess(()->Component.literal(message),false);return 1;
                }
                case "memory" -> {
                    String message="[JEPA] memory_mode="+settings.memory().name().toLowerCase(Locale.ROOT)+" species="+(Ecology.ENABLED?"cow,land_ecology":"cow");
                    s.sendSuccess(()->Component.literal(message),false);return 1;
                }
                case "performance" -> {
                    String summary="[JEPA] "+performanceStats();
                    s.sendSuccess(()->Component.literal(summary),false);return 1;
                }
                case "mode","rebirth" -> {
                    var waiting=Lineages.waiting(s.getLevel());
                    var counts=new TreeMap<String,Integer>();
                    for(Mind m:waiting)counts.merge(m.species(),1,Integer::sum);
                    String line="[JEPA] mode="+settings.mode()+" chance="+settings.chance()+"% pending="+waiting.size()
                        +" "+counts+" deaths="+deaths+" queued="+queued+" reborn="+reborn;
                    s.sendSuccess(()->Component.literal(line),false);return 1;
                }
                case "look" -> {
                    var probe=EntityTypes.VILLAGER.create(s.getLevel(),EntitySpawnReason.COMMAND);
                    if(probe==null)throw new IOException("villager unavailable");
                    probe.snapTo(s.getPosition(),s.getRotation().y,s.getRotation().x);
                    float[] rays=new float[128];
                    if(!Vision.read(s.getLevel(),probe,rays))throw new IOException("unloaded chunks");
                    var names=List.of("miss","solid","interactive","water","lava","living","item");
                    for(int i=0;i<7;i++) if(rays[57+i]==1) {
                        String text="[JEPA] center="+names.get(i)+" blocks="+rays[56]*12;
                        s.sendSuccess(()->Component.literal(text),false);
                    }
                    return 1;
                }
                case "inspect" -> {
                    for(Actor actor:actors.values())if(!actor.player && actor.entity.level()==s.getLevel()){
                        if(s.getEntity() instanceof Mob && actor.entity!=s.getEntity())continue;
                        String line="[JEPA] id="+actor.entity.getId()+" "+actor.brain.info()+" "+actor.info()+" "+actor.brain.mind.info()+actor.brain.ecologyInfo()+" manual="+test(actor.brain.bot);
                        s.sendSuccess(()->Component.literal(line),false);
                    }
                }
                case "spawn" -> {
                    var level=s.getLevel();
                    Mob e=kind.spawn(level);
                    e.snapTo(s.getPosition(),s.getRotation().y,0);
                    e.setCustomName(Component.literal("JEPA "+kind.id()));
                    if(!level.addFreshEntity(e)) throw new IOException("spawn failed");
                    if(!actors.containsKey(e))reconcile(e,((Managed)e).jepaTakeNew());
                }
                case "clear" -> clearBots();
                case "collect start" -> {
                    startRecording();collect=true;
                    for(Actor a:actors.values()){scheduler.cancel(a.ticket);a.reset(this);}
                }
                case "collect stop" -> {
                    collect=false;
                    for(Actor a:actors.values())a.stopFaunaCapture();
                    if(!hasPlayers())stopRecording();
                }
                case "record on" -> {
                    var p=s.getPlayerOrException();startRecording();players.put(p,new Actor(p,null));
                }
                case "record off" -> {players.remove(s.getPlayerOrException());if(!collect && !hasPlayers())stopRecording();}
                case "reload","rollback" -> install(cmd.equals("rollback"));
            }
            String message=cmd.startsWith("record")?cmd:cmd+" "+stats();
            s.sendSuccess(()->Component.literal("[JEPA] "+message),false);
            return 1;
        } catch(Exception e){s.sendFailure(Component.literal("[JEPA] "+e.getMessage()));return 0;}
    }
}
