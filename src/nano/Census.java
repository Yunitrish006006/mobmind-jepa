package nano;

import java.util.*;
import net.minecraft.commands.CommandSourceStack;
import net.minecraft.core.BlockPos;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.ResourceKey;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.Mob;
import net.minecraft.world.level.Level;

// Session-local accounting of visible living members of the supported species,
// independently of AI ownership. No chunk loads, UUID history or world scans.
public final class Census {
    private static final int SHIFT=6, GROUPS=16, PER_GROUP=4096, MAX_ROWS=8192;
    public enum Event {
        BIRTH(1), NATURAL(1), SPAWN(1), CONVERSION_IN(1), SPLIT(1), DIMENSION_IN(1),
        MIGRATION_IN(1), RELOAD(1), HIVE_OUT(1), BUCKET_OUT(1),
        DEATH(-1), CONVERSION_OUT(-1), DIMENSION_OUT(-1), MIGRATION_OUT(-1),
        DISAPPEAR(-1), REMOVED(-1), UNLOAD(-1), HIVE_IN(-1), BUCKET_IN(-1),
        REBORN(0); // A generation annotation, never another body.
        final int change;
        Event(int change){this.change=change;}
    }
    private static final Event[] EVENTS=Event.values();

    // One transient tag on the entity being added or discarded. Failed additions
    // retain no references here and cannot change any totals.
    public interface Marked {
        void jepaMarkEvent(Event event);
        Event jepaTakeEvent();
    }
    public static void mark(Entity entity,Event event){
        if(Ecology.ENABLED && entity instanceof Marked m)m.jepaMarkEvent(event);
    }

    private record Cell(ResourceKey<Level> dimension,Species kind,int x,int z){}
    private final Map<Cell,long[]> rows=new HashMap<>();
    private final List<IdentityHashMap<Mob,Cell>> groups=new ArrayList<>(GROUPS);
    private long overflow;
    private int next;
    Census(){
        for(int i=0;i<GROUPS;i++)groups.add(new IdentityHashMap<>());
    }
    void clear(){
        for(var group:groups)group.clear();
        rows.clear();
        overflow=next=0;
    }
    private IdentityHashMap<Mob,Cell> group(Mob mob){
        return groups.get(System.identityHashCode(mob)&(GROUPS-1));
    }
    private void count(Cell cell,Event event){
        long[] row=rows.get(cell);
        if(row==null){
            // Never silently evict the start of a region's time series.
            if(rows.size()>=MAX_ROWS){overflow++;return;}
            rows.put(cell,row=new long[EVENTS.length]);
        }
        row[event.ordinal()]++;
    }
    void load(Mob mob,boolean fresh){
        Event origin=((Marked)mob).jepaTakeEvent();
        Species kind=Species.of(mob);
        if(kind==null || !mob.isAlive())return;
        var group=group(mob);
        if(group.containsKey(mob))return;
        if(group.size()>=PER_GROUP){overflow++;return;}
        var cell=new Cell(mob.level().dimension(),kind,mob.getBlockX()>>SHIFT,mob.getBlockZ()>>SHIFT);
        group.put(mob,cell);
        if(origin==null || origin.change!=1)origin=fresh?Event.SPAWN:Event.RELOAD;
        count(cell,origin);
    }
    void reborn(Mob mob){
        Cell cell=group(mob).get(mob);
        if(cell!=null)count(cell,Event.REBORN);
    }
    private Cell move(Mob mob,Cell old){
        int x=mob.getBlockX()>>SHIFT,z=mob.getBlockZ()>>SHIFT;
        if(old.x==x && old.z==z || old.dimension!=mob.level().dimension())return old;
        Cell current=new Cell(old.dimension,old.kind,x,z);
        count(old,Event.MIGRATION_OUT);
        count(current,Event.MIGRATION_IN);
        return current;
    }
    // Each group is independently capped. No map key allocation for stationary mobs.
    void tick(){
        groups.get(next).replaceAll(this::move);
        next=(next+1)%GROUPS;
    }
    void leave(Mob mob,boolean died){
        Cell cell=group(mob).remove(mob);
        if(cell==null)return; // AFTER_DEATH and ENTITY_UNLOAD can both fire.
        Event tag=((Marked)mob).jepaTakeEvent();
        var reason=mob.getRemovalReason();
        Event exit;
        if(reason==Entity.RemovalReason.DISCARDED)
            exit=tag!=null && tag.change==-1?tag:Event.DISAPPEAR;
        else if(died)exit=Event.DEATH;
        else if(reason==Entity.RemovalReason.CHANGED_DIMENSION)exit=Event.DIMENSION_OUT;
        else if(reason==Entity.RemovalReason.KILLED)exit=Event.REMOVED;
        else exit=Event.UNLOAD; // Includes loss of visibility with no removal reason.
        count(move(mob,cell),exit);
    }
    int report(CommandSourceStack source,Species kind){
        if(!Ecology.ENABLED){
            source.sendFailure(Component.literal("[JEPA] region requires ecology=on"));
            return 0;
        }
        var level=source.getLevel();
        var pos=BlockPos.containing(source.getPosition());
        Cell cell=new Cell(level.dimension(),kind,pos.getX()>>SHIFT,pos.getZ()>>SHIFT);
        // Synchronize the requested species before comparing its observed positions
        // with the event ledger. This also catches teleports between scheduled samples.
        int live=0;
        for(var group:groups)for(var entry:group.entrySet()){
            var old=entry.getValue();
            if(old.kind!=kind || old.dimension!=cell.dimension)continue;
            Mob mob=entry.getKey();
            var here=move(mob,old);
            if(here!=old)entry.setValue(here);
            if(here.equals(cell) && mob.isAlive() && mob.level()==level)live++;
        }
        long[] row=rows.get(cell);
        var text=new StringBuilder("[JEPA] region=").append(kind.id())
            .append(" dimension=").append(cell.dimension.identifier())
            .append(" rx=").append(cell.x).append(" rz=").append(cell.z)
            .append(" live=").append(live);
        long balance=0;
        for(Event event:EVENTS){
            long n=row==null?0:row[event.ordinal()];
            balance+=event.change*n;
            text.append(' ').append(event.name().toLowerCase(Locale.ROOT)).append('=').append(n);
        }
        text.append(" overflow=").append(overflow).append(" residual=").append(live-balance);
        source.sendSuccess(()->Component.literal(text.toString()),false);
        return 1;
    }
}
