package nano;

import java.util.Arrays;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.pathfinder.PathType;

// Only during a JEPA moveTo call, below vanilla's position cache. This is
// the raw type of an immutable state, before neighbour and mob adjustments.
public final class PathMemo {
    public static final boolean VERIFY=Boolean.getBoolean("jepa.verifySearch");
    public interface Access { PathMemo jepaMemo(); }
    private final BlockState[] states=new BlockState[64];
    private final PathType[] types=new PathType[64];
    private Thread owner;
    long hits,misses;

    boolean enter(){
        if(owner!=null)return false;
        owner=Thread.currentThread();
        return true;
    }
    void exit(){
        owner=null;
        Arrays.fill(states,null);
    }
    public boolean active(){return owner==Thread.currentThread();}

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
