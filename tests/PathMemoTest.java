package nano;

import net.minecraft.world.level.pathfinder.PathType;

public final class PathMemoTest {
    private static final class View implements PathMemo.Context {
        final PathMemo memo=new PathMemo();
        int x,y,z,reads;
        boolean invalidate;
        PathType special=PathType.OPEN;
        public PathMemo jepaActiveMemo(){return memo.active()?memo:null;}
        public PathType getPathTypeFromState(int x,int y,int z){
            reads++;
            if(invalidate)memo.invalidate();
            if(x==this.x && y==this.y && z==this.z)return special;
            return y<0?PathType.BLOCKED:PathType.OPEN;
        }
    }

    public static void main(String[] args){
        var view=new View();
        var memo=view.memo;
        assert !memo.plainNeighbours(view,0,-1,0);
        assert memo.enter();
        assert memo.plainNeighbours(view,0,-1,0);
        assert view.reads==24 && memo.columnHits==0 && memo.columnMisses==8;
        assert memo.plainNeighbours(view,1,-1,0);
        assert view.reads==36 && memo.columnHits==4 && memo.columnMisses==12;
        assert memo.plainNeighbours(view,1,-1,0);
        assert view.reads==36 && memo.columnHits==12;
        assert !memo.plainNeighbours(new View(),0,-1,0);
        memo.invalidate();
        assert !memo.plainNeighbours(view,1,-1,0);
        memo.exit();
        assert memo.columnHits==0 && memo.columnMisses==0;

        // Same array slot at another elevation or 16 blocks away must miss.
        for(int offset:new int[]{-16,0,16}){
            assert memo.enter();
            assert memo.plainNeighbours(view,1,-1,0);
            view.x=offset;view.y=offset==0?1:-1;view.z=0;
            view.special=PathType.FIRE;
            assert !memo.plainNeighbours(view,1+offset,view.y,0);
            view.special=PathType.OPEN;
            memo.exit();
        }
        // All heights, the all-zero position, signed coordinates and the
        // excluded centre column. Never cache a partial scan as safe.
        for(var type:PathType.values()){
            if(type==PathType.OPEN || type==PathType.BLOCKED)continue;
            view.special=type;
            for(int dx=-1;dx<=1;dx++)for(int dz=-1;dz<=1;dz++)for(int dy=-1;dy<=1;dy++){
                assert memo.enter();
                view.x=dx+1;view.y=dy;view.z=dz;
                boolean centre=dx==0 && dz==0;
                assert memo.plainNeighbours(view,1,0,0)==centre;
                assert memo.plainNeighbours(view,1,0,0)==centre;
                assert memo.fallbacks==(centre?0:2);
                memo.exit();
            }
        }
        assert memo.enter();
        view.special=PathType.OPEN;
        view.invalidate=true;
        assert !memo.plainNeighbours(view,0,0,0);
        memo.exit();
        System.out.println("Scoped path columns, terrain invalidation and special types OK");
    }
}
