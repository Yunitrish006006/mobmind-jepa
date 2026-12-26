package nano;

import java.util.List;
import nano.mixin.MovementData;
import net.minecraft.core.Direction;
import net.minecraft.util.debug.DebugSubscriptions;
import net.minecraft.world.level.BlockGetter;
import java.util.concurrent.ThreadLocalRandom;
import net.minecraft.core.BlockPos;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.util.Mth;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EntityTypes;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.chunk.LevelChunk;
import net.minecraft.world.level.chunk.LevelChunkSection;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.Vec3;
import net.minecraft.world.phys.shapes.Shapes;
import net.minecraft.world.phys.shapes.VoxelShape;

// A grounded downward step on continuous full blocks can only lose its Y
// component. Vanilla still collects entity collisions before this call and
// handles travel, pushes, friction, damage and block effects afterwards.
public final class FlatFloor {
    private static final double EPS=1e-7;
    private final BlockPos.MutableBlockPos pos=new BlockPos.MutableBlockPos();
    private String mode="off";
    private long attempts,hits,checked,mismatch,sectionScans,chunkScans;

    static final int WARMUP=1000, INTERVAL=1000;
    private final FloorCompatibility policy;
    private long sampledHits;
    private int slot;

    FlatFloor(){this(new FloorCompatibility("off","unconfigured"));}
    FlatFloor(FloorCompatibility policy){this.policy=policy;}
    static FlatFloor configured(){
        var floor=new FlatFloor(FloorCompatibility.inspect());
        floor.select(System.getProperty("jepa.floor","auto"));
        System.out.println("[JEPA]"+floor.stats());
        return floor;
    }
    static boolean trustedRoot(String id){
        return switch(id){
            case "minecraft","java","fabricloader","fabric-api","mc_jepa_nano" -> true;
            default -> false;
        };
    }
    boolean select(String next){
        if(!next.equals("off") && mismatch!=0)return false;
        if(next.equals("auto"))next=policy.mode();
        else if(!next.equals("off") && !next.equals("on") && !next.equals("verify"))return false;
        mode=next;
        return true;
    }
    String stats(){
        return " floor="+mode+" floor_auto="+policy.mode()+" floor_reason="+(mismatch!=0?"mismatch":policy.reason())
            +" floor_sample_hits="+sampledHits+" floor_attempts="+attempts+" floor_hits="+hits
            +" floor_checked="+checked+" floor_mismatch="+mismatch
            +" floor_section_scans="+sectionScans+" floor_chunk_scans="+chunkScans
            +support.stats("support")+contact.stats("contact");
    }

    public static FlatFloor forStep(Entity e,Level level){
        if(!(level instanceof ServerLevel server) || !server.getServer().isSameThread()
            || !(e instanceof net.minecraft.world.entity.Mob mob) || e.level()!=level || (e.getType()!=EntityTypes.COW && e.getType()!=EntityTypes.VILLAGER))
            return null;
        var floor=Nano.floor();
        return floor==null || floor.mode.equals("off") || !Nano.managed(mob)?null:floor;
    }
    // Called exactly once per eligible step. Randomize within each window
    // so a fixed order of entities cannot always select the same animal.
    public boolean needsCheck(){
        if(!mode.equals("sample"))return mode.equals("verify");
        long index=sampledHits++;
        if(index<WARMUP)return true;
        int offset=(int)((index-WARMUP)%INTERVAL);
        if(offset==0)slot=ThreadLocalRandom.current().nextInt(INTERVAL);
        return offset==slot;
    }
    public void compare(Entity entity,Vec3 expected,Vec3 actual){
        checked++;
        if(!expected.equals(actual)){
            mismatch++;
            String previous=mode;
            mode="off";
            System.err.println("[JEPA] Flat step mismatch, disabled until restart. mode="+previous
                +" policy="+policy.reason()+" type="+entity.getType()+" dimension="+entity.level().dimension()
                +" pos="+entity.blockPosition()+" predicted="+expected+" actual="+actual);
        }
    }

    public Vec3 step(Entity e,Vec3 movement,AABB box,Level level,List<VoxelShape> entities){
        attempts++;
        if(!entities.isEmpty() || !e.onGround() || e.isPassenger() || e.isInWater() || e.isInLava()
            || !(movement.y < -EPS && movement.y >= -.5) || !stride(movement.x) || !stride(movement.z)
            || box.minY!=e.getBlockY() || box.getYsize()>2 || box.getXsize()>1 || box.getZsize()>1)
            return null;
        var swept=box.expandTowards(movement);
        if(level.getWorldBorder().isInsideCloseToBorder(e,swept) || !clear(level,swept))return null;
        hits++;
        return new Vec3(movement.x==0?0:movement.x,0,movement.z==0?0:movement.z);
    }

    private static boolean stride(double d){
        return d==0 || (Math.abs(d)>=EPS && Math.abs(d)<=.5);
    }

    // Include the same one-block shell as BlockCollisions. Any palette that
    // may contain an overhanging shape or moving piston requires vanilla.
    // No cached coordinates or states survive block edits, even in one tick.
    boolean clear(Level level,AABB area){
        int x0=Mth.floor(area.minX-EPS),x1=Mth.floor(area.maxX+EPS);
        int z0=Mth.floor(area.minZ-EPS),z1=Mth.floor(area.maxZ+EPS);
        int base=Mth.floor(area.minY),top=Mth.floor(area.maxY+EPS);
        if(!level.isInsideBuildHeight(base-1) || !level.isInsideBuildHeight(top+1))return false;
        int first=level.getSectionIndex(base-1),last=level.getSectionIndex(top+1);
        for(int cx=(x0-1)>>4;cx<=(x1+1)>>4;cx++){
            for(int cz=(z0-1)>>4;cz<=(z1+1)>>4;cz++){
                if(!(level.getChunkForCollisions(cx,cz) instanceof LevelChunk chunk))return false;
                for(int sy=first;sy<=last;sy++){
                    var section=chunk.getSection(sy);
                    if(section.maybeHas(s->s.hasLargeCollisionShape() || s.is(Blocks.MOVING_PISTON)))return false;
                }
                if(!columns(level,chunk,Math.max(x0,cx<<4),Math.min(x1,(cx<<4)+15),
                        base,top,Math.max(z0,cz<<4),Math.min(z1,(cz<<4)+15),true))return false;
            }
        }
        return true;
    }
    // Independent verification streams keep the old floor sample rate unchanged.
    static final class Counter {
        boolean enabled;
        long hits,checked,sampled;
        int slot;
        Counter(String name){enabled=!"off".equals(System.getProperty("jepa."+name));}
        boolean check(String mode){
            hits++;
            boolean verify=mode.equals("verify");
            if(mode.equals("sample")){
                long index=sampled++;
                if(index<WARMUP)verify=true;
                else{
                    int offset=(int)((index-WARMUP)%INTERVAL);
                    if(offset==0)slot=ThreadLocalRandom.current().nextInt(INTERVAL);
                    verify=offset==slot;
                }
            }
            if(verify)checked++;
            return verify;
        }
        String stats(String name){
            return " "+name+"="+(enabled?"on":"off")+" "+name+"_hits="+hits+" "+name+"_checked="+checked;
        }
    }
    final Counter support=new Counter("support"),contact=new Counter("contact");
    public boolean supportEnabled(){return support.enabled;}
    public boolean checkSupport(){return support.check(mode);}
    public void reject(Entity e,String why){
        mismatch++;
        mode="off";
        System.err.println("[JEPA] Ground mismatch, disabled until restart. "+why
            +" type="+e.getType()+" dimension="+e.level().dimension()+" pos="+e.blockPosition());
    }

    // Reuse the same-move flat step's center column. Revalidate at contact:
    // setPos can run callbacks that change blocks. Never use the displaced
    // second support search, nor a tie at a block edge.
    public BlockPos support(Entity e,AABB feet){
        double x=e.getX(),z=e.getZ();
        if(!support.enabled || feet.maxY!=e.getY() || e.getY()!=e.getBlockY()
            || feet.minY!=feet.maxY-1e-6 || x<=feet.minX || x>=feet.maxX || z<=feet.minZ || z>=feet.maxZ
            || Math.abs(x-Math.rint(x))<EPS || Math.abs(z-Math.rint(z))<EPS
            || !clear(e.level(),feet))return null;
        return e.blockPosition().below();
    }

    // Only bypass the inside-block visitor. Ground stepOn, fall damage,
    // collector flush, rain and fire updates still run in their normal order.
    public boolean skipAir(Entity e,List<?> movements){
        if(!contact.enabled || movements.size()!=1 || !e.isAlive() || !e.onGround()
            || e.isPassenger() || e.isInWater() || e.isInLava()
            || !(movements.getFirst() instanceof MovementData move)
            || !(e.level() instanceof ServerLevel level)
            || level.getServer().debugSubscribers().hasAnySubscriberFor(DebugSubscriptions.ENTITY_BLOCK_INTERSECTIONS))
            return false;
        Vec3 to=move.jepaTo(),from=move.jepaFrom();
        if(!to.equals(e.position()) || from.y!=to.y || to.y!=e.getBlockY()
            || !stride(from.x-to.x) || !stride(from.z-to.z))return false;
        AABB box=e.getBoundingBox();
        if(box.minY!=to.y || box.getYsize()>2 || box.getXsize()>1 || box.getZsize()>1
            || !e.getDimensions(e.getPose()).makeBoundingBox(to).equals(box))return false;
        if(!air(level,box.expandTowards(from.x-to.x,0,from.z-to.z)))return false;
        if(!contact.check(mode))return true;
        if(!checkAir(level,move,box.deflate((double)1e-5f)))reject(e,"non-air on native contact path");
        return false;
    }

    boolean air(Level level,AABB area){
        int x0=Mth.floor(area.minX-EPS),x1=Mth.floor(area.maxX+EPS);
        int z0=Mth.floor(area.minZ-EPS),z1=Mth.floor(area.maxZ+EPS);
        int y0=Mth.floor(area.minY),y1=Mth.floor(area.maxY+EPS);
        if(!level.isInsideBuildHeight(y0) || !level.isInsideBuildHeight(y1))return false;
        for(int cx=x0>>4;cx<=x1>>4;cx++)for(int cz=z0>>4;cz<=z1>>4;cz++){
            if(!(level.getChunkForCollisions(cx,cz) instanceof LevelChunk chunk))return false;
            if(!columns(level,chunk,Math.max(x0,cx<<4),Math.min(x1,(cx<<4)+15),
                    y0,y1,Math.max(z0,cz<<4),Math.min(z1,(cz<<4)+15),false))return false;
        }
        return true;
    }

    // The caller clips X/Z to this chunk. The collision shell may cross
    // another section even though the actual columns fit in one.
    private boolean columns(Level level,LevelChunk chunk,int x0,int x1,int y0,int y1,int z0,int z1,boolean ground){
        if(x0>x1 || z0>z1)return true; // shell only
        // Extra mods and custom chunks keep their getBlockState hooks,
        // even if an operator explicitly selects on or verify.
        if((y0>>4)==(y1>>4) && policy.mode().equals("on") && chunk.getClass()==LevelChunk.class){
            var section=chunk.getSection(chunk.getSectionIndex(y0));
            if(section.getClass()==LevelChunkSection.class){
                sectionScans++;
                return sectionColumns(level,section,x0,x1,y0,y1,z0,z1,ground);
            }
        }
        chunkScans++;
        for(int x=x0;x<=x1;x++)for(int z=z0;z<=z1;z++){
            if(ground){
                pos.set(x,y0,z);
                if(!full(level,pos,chunk.getBlockState(pos)))return false;
            }
            for(int y=ground?y0+1:y0;y<=y1;y++)
                if(!passableAir(chunk.getBlockState(pos.set(x,y,z))))return false;
        }
        return true;
    }

    // Match LevelChunk.getBlockState's empty-section rule. Keep world
    // coordinates for the collision shape and only mask palette indices.
    boolean sectionColumns(BlockGetter level,LevelChunkSection section,int x0,int x1,int y0,int y1,int z0,int z1,boolean ground){
        if(section.hasOnlyAir())return !ground;
        for(int x=x0;x<=x1;x++)for(int z=z0;z<=z1;z++){
            if(ground){
                pos.set(x,y0,z);
                if(!full(level,pos,section.getBlockState(x&15,y0&15,z&15)))return false;
            }
            for(int y=ground?y0+1:y0;y<=y1;y++)
                if(!passableAir(section.getBlockState(x&15,y&15,z&15)))return false;
        }
        return true;
    }

    private static boolean full(BlockGetter level,BlockPos pos,BlockState state){
        return Terrain.known(state) && state.getCollisionShape(level,pos)==Shapes.block();
    }
    private static boolean passableAir(BlockState state){
        var block=state.getBlock();
        return block==Blocks.AIR || block==Blocks.CAVE_AIR;
    }

    private static boolean checkAir(Level level,MovementData move,AABB end){
        Vec3 start=move.jepaFrom(),to=move.jepaTo(),delta=to.subtract(start);
        BlockGetter.BlockStepVisitor visit=(pos,step)->level.getBlockState(pos).isAir();
        if(move.jepaAxes().isEmpty() || delta.lengthSqr()==0)
            return BlockGetter.forEachBlockIntersectedBetween(start,to,end,visit);
        for(var axis:Direction.axisStepOrder(move.jepaAxes().get())){
            double distance=delta.get(axis);
            if(distance==0)continue;
            Vec3 next=start.relative(axis.getPositive(),distance);
            if(!BlockGetter.forEachBlockIntersectedBetween(start,next,end.move(next.subtract(to)),visit))return false;
            start=next;
        }
        return true;
    }
}
