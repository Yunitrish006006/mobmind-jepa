package nano;

import java.lang.reflect.Proxy;
import java.util.ArrayList;
import java.util.Random;
import net.minecraft.core.SectionPos;
import net.minecraft.util.Continuation;
import net.minecraft.world.level.entity.EntityAccess;
import net.minecraft.world.level.entity.EntitySection;
import net.minecraft.world.level.entity.EntitySectionStorage;
import net.minecraft.world.level.entity.Visibility;
import net.minecraft.world.phys.AABB;

// Use the server jar's actual sorted-set traversal as oracle. No world needed.
public final class SpatialSectionsTest {
    private static final EntitySectionStorage<EntityAccess> storage=
        new EntitySectionStorage<>(EntityAccess.class,key->Visibility.TRACKED);
    private static final EntityAccess member=(EntityAccess)Proxy.newProxyInstance(
        EntityAccess.class.getClassLoader(),new Class<?>[]{EntityAccess.class},
        (proxy,method,args)->{throw new AssertionError(method);});

    private static void compare(AABB box){
        var expected=new ArrayList<EntitySection<EntityAccess>>();
        var actual=new ArrayList<EntitySection<EntityAccess>>();
        storage.forEachAccessibleNonEmptySection(box,s->{expected.add(s);return Continuation.CONTINUE;});
        boolean used=SpatialCache.visitSmall(storage,box,s->{actual.add(s);return Continuation.CONTINUE;});
        if(!used || !expected.equals(actual))throw new AssertionError("Section order for "+box);
    }
    private static void fallback(AABB box){
        if(SpatialCache.visitSmall(storage,box,s->{throw new AssertionError("Partial scan");}))
            throw new AssertionError("Expected vanilla traversal for "+box);
    }
    private static void checkOverlap(AABB box,AABB area){
        if(SpatialCache.Entries.Entry.overlaps(box,area)!=box.intersects(area))
            throw new AssertionError("Candidate intersection for "+box+" vs "+area);
    }
    private static void intersections(){
        var area=new AABB(-1,-1,-1,1,1,1);
        // Contact, a single representable step on either side and invalid boxes.
        for(double p:new double[]{Math.nextDown(-1d),-1,Math.nextUp(-1d),Math.nextDown(1d),1,
                Math.nextUp(1d),Double.NaN,Double.NEGATIVE_INFINITY,Double.POSITIVE_INFINITY}){
            for(var point:new AABB[]{new AABB(p,0,0,p,0,0),new AABB(0,p,0,0,p,0),new AABB(0,0,p,0,0,p)}){
                checkOverlap(point,area);
                checkOverlap(area,point);
            }
        }
        // A special entity can supply a box with custom intersection semantics.
        checkOverlap(new AABB(2,2,2,3,3,3){
            @Override public boolean intersects(AABB query){return true;}
        },area);
        var random=new Random(9264);
        var boxes=new AABB[SpatialCache.Entries.MAX_SIZE];
        for(int i=0;i<boxes.length;i++){
            double x=random.nextDouble(6),y=random.nextDouble(3),z=random.nextDouble(6);
            boxes[i]=new AABB(x,y,z,x+random.nextDouble(2),y+random.nextDouble(4),z+random.nextDouble(2));
        }
        for(var query:boxes)for(var box:boxes)checkOverlap(box,query);
    }
    public static void main(String[] args){
        intersections();
        for(int x=-3;x<=3;x++)for(int z=-3;z<=3;z++)for(int y=-3;y<=3;y++)
            storage.getOrCreateSection(SectionPos.asLong(x,y,z)).add(member);
        // All eight sections at the origin, then same-tick visibility,
        // section removal, empty replacement and new membership.
        var origin=new AABB(-.1,-.1,-.1,.1,.1,.1);
        compare(origin);
        long key=SectionPos.asLong(0,0,0);
        storage.getSection(key).updateChunkStatus(Visibility.HIDDEN);
        compare(origin);
        storage.getSection(key).updateChunkStatus(Visibility.TICKING);
        compare(origin);
        storage.remove(key);
        compare(origin);
        storage.getOrCreateSection(key);
        compare(origin);
        storage.getSection(key).add(member);
        compare(origin);
        // One representable double either side of every affected margin.
        for(int i=-2;i<=2;i++)for(int offset:new int[]{-2,0,2,4}){
            double edge=16*i+offset;
            for(double a:new double[]{Math.nextDown(edge),edge,Math.nextUp(edge)})
                compare(new AABB(a,a,a,a,a,a));
        }
        var random=new Random(914);
        for(int i=0;i<10_000;i++){
            double x=random.nextDouble(-40,40),y=random.nextDouble(-40,40),z=random.nextDouble(-40,40);
            compare(new AABB(x,y,z,x+random.nextDouble(12),y+random.nextDouble(12),z+random.nextDouble(12)));
        }
        fallback(origin.inflate(20));
        fallback(origin.move(0,10_000_000,0));
        fallback(origin.move(40_000_000,0,0));
        fallback(origin.move(0,0,-40_000_000));
        fallback(origin.move(Double.NaN,0,0));
        fallback(new AABB(-Double.MAX_VALUE,0,0,0,1,1));
        System.out.println("Spatial section traversal parity passed");
    }
}
