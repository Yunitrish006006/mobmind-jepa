package nano;

import java.util.List;
import java.util.concurrent.ThreadLocalRandom;
import net.minecraft.core.BlockPos;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.util.Mth;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EntityTypes;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.chunk.LevelChunk;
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
    private long attempts,hits,checked,mismatch;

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
            +" floor_checked="+checked+" floor_mismatch="+mismatch;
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
        for(int cx=(x0-1)>>4;cx<=(x1+1)>>4;cx++){
            for(int cz=(z0-1)>>4;cz<=(z1+1)>>4;cz++){
                if(!(level.getChunkForCollisions(cx,cz) instanceof LevelChunk chunk))return false;
                for(int sy=level.getSectionIndex(base-1);sy<=level.getSectionIndex(top+1);sy++){
                    var section=chunk.getSection(sy);
                    if(section.maybeHas(s->s.hasLargeCollisionShape() || s.is(Blocks.MOVING_PISTON)))return false;
                }
                int maxX=Math.min(x1,(cx<<4)+15),maxZ=Math.min(z1,(cz<<4)+15);
                for(int x=Math.max(x0,cx<<4);x<=maxX;x++)for(int z=Math.max(z0,cz<<4);z<=maxZ;z++){
                    var state=chunk.getBlockState(pos.set(x,base,z));
                    if(!Terrain.known(state) || state.getCollisionShape(level,pos)!=Shapes.block())return false;
                    for(int y=base+1;y<=top;y++){
                        var block=chunk.getBlockState(pos.set(x,y,z)).getBlock();
                        if(block!=Blocks.AIR && block!=Blocks.CAVE_AIR)return false;
                    }
                }
            }
        }
        return true;
    }
}
