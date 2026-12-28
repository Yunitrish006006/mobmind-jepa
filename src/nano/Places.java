package nano;

import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.Objects;

// Immutable snapshots for entity attachments. No world access, UUIDs or entity references.
record Places(List<Site> sites) {
    enum Mode { OFF, PLACES, ADAPTIVE }
    enum Kind { FOOD, HURT, SAFE, HUNT }
    static final int LIMIT=8, DAY=24000;
    static final Places EMPTY=new Places(List.of());

    Places {
        sites=List.copyOf(sites);
        if(sites.size()>LIMIT)throw new IllegalArgumentException("Too many remembered places");
    }
    record Site(Kind kind,String dimension,int x,int y,int z,long tick,int strength) {
        Site {
            Objects.requireNonNull(kind);
            Objects.requireNonNull(dimension);
            if(strength<1 || strength>4)throw new IllegalArgumentException("Invalid place strength");
        }
        Site weaker(){return new Site(kind,dimension,x,y,z,tick,strength-1);}
        double weight(long now,Mode mode){
            if(mode==Mode.OFF || now<tick)return 0;
            return Math.max(0,(mode==Mode.PLACES?1:strength)-(now-tick)/(double)DAY);
        }
        double distanceSq(double px,double pz){
            double dx=px-x-.5,dz=pz-z-.5;
            return dx*dx+dz*dz;
        }
        boolean nearLevel(String dim,int py){
            return dimension.equals(dim) && Math.abs((long)y-py)<=3;
        }
    }

    Places recordVisit(Kind kind,String dim,int x,int y,int z,long now,Mode mode){
        if(mode==Mode.OFF)return this;
        var updated=new ArrayList<Site>(LIMIT);
        int strength=1,weakest=0;
        for(Site s:sites){
            // PLACES changes ranking, not the lifetime of previously learned evidence.
            double weight=s.weight(now,Mode.ADAPTIVE);
            if(weight<=0)continue;
            if(s.kind==kind && s.dimension.equals(dim) && s.y==y && s.distanceSq(x+.5,z+.5)<=2){
                strength=Math.min(4,(int)Math.ceil(weight)+(mode==Mode.ADAPTIVE?1:0));
                continue;
            }
            if(!updated.isEmpty() && weight<updated.get(weakest).weight(now,mode))weakest=updated.size();
            updated.add(s);
        }
        if(updated.size()==LIMIT)updated.remove(weakest);
        updated.add(new Site(kind,dim,x,y,z,now,strength));
        return new Places(updated);
    }

    // A failed visit must never refresh a memory or extend its expiry.
    Places contradict(Site site,long now,Mode mode){
        if(mode!=Mode.ADAPTIVE || site.weight(now,mode)<=0 || !sites.contains(site))return this;
        var updated=new ArrayList<>(sites);
        updated.remove(site);
        if(site.weight(now,mode)>1)
            updated.add(site.weaker());
        return updated.isEmpty()?EMPTY:new Places(updated);
    }

    Site food(String dim,double x,int y,double z,long now,Mode mode){
        return food(dim,x,y,z,now,mode,null);
    }
    Site food(String dim,double x,int y,double z,long now,Mode mode,Map<Site,Long> retries){
        Site result=null;
        double best=0;
        for(Site s:sites){
            if((s.kind!=Kind.FOOD && s.kind!=Kind.HUNT) || !s.nearLevel(dim,y))continue;
            if(retries!=null && now<retries.getOrDefault(s,0L))continue;
            double distance=s.distanceSq(x,z);
            if(distance>24*24)continue;
            double score=s.weight(now,mode)/(16+distance);
            if(score>best){best=score;result=s;}
        }
        return result;
    }

    // Only consider refuges in the escape cone. A new injury overrides older trust.
    Site refuge(String dim,double x,int y,double z,long now,Mode mode,double dx,double dz){
        Site best=null;
        double score=0;
        for(Site s:sites){
            if(s.kind!=Kind.SAFE || !s.nearLevel(dim,y))continue;
            double d=s.distanceSq(x,z);
            if(d<4 || d>144)continue;
            double dot=(s.x+.5-x)*dx+(s.z+.5-z)*dz;
            if(dot<=0 || 2*dot*dot<d*(dx*dx+dz*dz))continue;
            double value=s.weight(now,mode)/d;
            if(value>score && hazard(dim,s.x+.5,y,s.z+.5,now,mode,false)==0){
                best=s;score=value;
            }
        }
        return best;
    }

    private static double clearanceRadius(double weight){
        return 2.25*Math.min(1,weight*1.5);
    }

    // Steer along the tangent of the nearest remembered danger on the food route.
    // Scoring only the next position can otherwise make waiting win forever.
    float detour(String dim,double x,int y,double z,long now,Mode mode,float desired,double range){
        double nearest=Math.min(5,range);
        float heading=desired;
        for(Site s:sites){
            if(s.kind!=Kind.HURT || !s.nearLevel(dim,y))continue;
            double radius=clearanceRadius(s.weight(now,mode));
            double distance=Math.sqrt(s.distanceSq(x,z));
            if(radius<=0 || distance>=nearest || distance<.01)continue;
            double bearing=Math.toDegrees(Math.atan2(x-s.x-.5,s.z+.5-z));
            double angle=Math.IEEEremainder(bearing-desired,360);
            double clearance=Math.toDegrees(Math.asin(Math.min(1,radius/distance)));
            if(Math.abs(angle)>=clearance)continue;
            heading=(float)(bearing+(angle>0?-clearance:clearance));
            nearest=distance;
        }
        return heading;
    }

    // Once steering around a site, reward clearance only up to the tangent.
    // Otherwise the wider avoidance gradient keeps pushing the animal away.
    double hazard(String dim,double x,int y,double z,long now,Mode mode,boolean guided){
        double cost=0;
        for(Site s:sites){
            if(s.kind!=Kind.HURT || !s.nearLevel(dim,y))continue;
            double d=s.distanceSq(x,z);
            if(d>=25)continue;
            double weight=s.weight(now,mode);
            double radius=guided?clearanceRadius(weight):5;
            double r2=radius*radius;
            if(d<r2)cost=Math.max(cost,weight*(r2-d)/(r2+6*d));
        }
        return cost;
    }
}
