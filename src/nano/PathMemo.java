package nano;

import java.util.Arrays;
import net.minecraft.core.BlockPos;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.pathfinder.PathType;

// Scoped to one JEPA moveTo. No paths, costs or mob decisions are reused.
public final class PathMemo {
    public static final boolean VERIFY=Boolean.getBoolean("jepa.verifySearch");
    public interface Access {
        PathMemo jepaMemo();
        PathMemo jepaActiveMemo();
    }
    public interface Context {
        PathMemo jepaActiveMemo();
        PathType getPathTypeFromState(int x,int y,int z);
    }
    private final BlockState[] states=new BlockState[64];
    private final PathType[] types=new PathType[64];
    private final long[] columns=new long[16*16];
    private Context context;
    private boolean invalidated;
    private Thread owner;
    long hits,misses;
    long columnHits,columnMisses,fallbacks,checks;

    boolean enter(){
        if(owner!=null)return false;
        owner=Thread.currentThread();
        return true;
    }
    void exit(){
        owner=null;
        if(context!=null){
            context=null;
            Arrays.fill(columns,0);
        }
        invalidated=false;
        Arrays.fill(states,null);
        hits=misses=columnHits=columnMisses=fallbacks=checks=0;
    }
    public boolean active(){return owner==Thread.currentThread();}

    public void invalidate(){invalidated=true;}

    // Vanilla examines 8 columns, each 3 blocks tall. Only certify columns
    // with entirely ordinary raw types. On any other type vanilla handles
    // all 24 positions, including its ordering of competing hazards.
    public boolean plainNeighbours(Context view,int x,int y,int z){
        if(!active() || invalidated)return false;
        if(context==null)context=view;
        if(context!=view)return false;
        for(int dx=-1;dx<=1;dx++){
            for(int dz=-1;dz<=1;dz++){
                if(dx==0 && dz==0)continue;
                int cx=x+dx,cz=z+dz;
                int slot=(cx&15)<<4 | (cz&15);
                long key=BlockPos.asLong(cx,y,cz);
                // Zero denotes empty. The world origin always takes the miss path.
                if(key!=0 && columns[slot]==key){columnHits++;continue;}
                columnMisses++;
                if(!plain(view.getPathTypeFromState(cx,y-1,cz))
                    || !plain(view.getPathTypeFromState(cx,y,cz))
                    || !plain(view.getPathTypeFromState(cx,y+1,cz))){
                    fallbacks++;
                    return false;
                }
                columns[slot]=key;
            }
        }
        // A mod callback may invalidate terrain during a lookup.
        return !invalidated;
    }
    private static boolean plain(PathType type){return type==PathType.OPEN || type==PathType.BLOCKED;}

    public void verifyNeighbours(PathType expected,PathType actual){
        checks++;
        if(actual!=expected)throw new IllegalStateException("Path neighbour mismatch: "+expected+" vs "+actual);
    }

    public PathType lookup(BlockState state){
        int i=System.identityHashCode(state)&(states.length-1);
        if(states[i]!=state)return null;
        hits++;
        return types[i];
    }
    public void remember(BlockState state,PathType type){
        if(!Terrain.known(state))return;
        int i=System.identityHashCode(state)&(states.length-1);
        states[i]=state;
        types[i]=type;
        misses++;
    }
}
