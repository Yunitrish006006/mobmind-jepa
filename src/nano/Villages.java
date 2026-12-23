package nano;

import nano.mixin.SectionLookup;
import net.minecraft.core.BlockPos;
import net.minecraft.core.SectionPos;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.tags.PoiTypeTags;
import net.minecraft.world.entity.ai.village.poi.PoiManager;
import net.minecraft.world.entity.ai.village.poi.PoiSection;

// Same inclusive 3D sphere as PoiManager.find, without traversing entire
// columns. Read the live records each time, including unclaimed POIs.
final class Villages {
    private static final int RADIUS=32;
    private static final boolean VERIFY=Boolean.getBoolean("jepa.verifySearch");

    static int distance(int coordinate,int section){
        int min=section<<4;
        return Math.max(0,Math.max(min-coordinate,coordinate-(min+15)));
    }

    static boolean original(ServerLevel level,BlockPos pos){
        return level.getPoiManager().find(p->p.is(PoiTypeTags.VILLAGE),p->true,pos,RADIUS,
            PoiManager.Occupancy.ANY).isPresent();
    }

    @SuppressWarnings("unchecked")
    static boolean nearby(ServerLevel level,BlockPos pos){
        var manager=level.getPoiManager();
        boolean found=search((SectionLookup<PoiSection>)manager,pos,level.getMinSectionY(),level.getMaxSectionY());
        if(VERIFY && found!=original(level,pos))throw new IllegalStateException("POI mismatch at "+pos);
        return found;
    }

    private static boolean search(SectionLookup<PoiSection> lookup,BlockPos pos,int bottom,int top){
        int x=pos.getX(),y=pos.getY(),z=pos.getZ();
        int minY=Math.max(bottom,(y-RADIUS)>>4),maxY=Math.min(top,(y+RADIUS)>>4);
        for(int sx=(x-RADIUS)>>4;sx<=(x+RADIUS)>>4;sx++){
            int dx=distance(x,sx);
            for(int sz=(z-RADIUS)>>4;sz<=(z+RADIUS)>>4;sz++){
                int dz=distance(z,sz);
                int remaining=RADIUS*RADIUS-dx*dx-dz*dz;
                if(remaining<0)continue;
                for(int sy=minY;sy<=maxY;sy++){
                    int dy=distance(y,sy);
                    if(dy*dy>remaining)continue;
                    var section=lookup.jepaSection(SectionPos.asLong(sx,sy,sz));
                    if(section.isPresent() && section.get().getRecords(p->p.is(PoiTypeTags.VILLAGE),
                            PoiManager.Occupancy.ANY).anyMatch(p->p.getPos().distSqr(pos)<=RADIUS*RADIUS))
                        return true;
                }
            }
        }
        return false;
    }
}
