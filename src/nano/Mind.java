package nano;

import java.util.Locale;
import java.util.UUID;

// No body state or learned neural weights here. Only a small, individual profile.
record Mind(String species, String lineage, int life, int temperament, int injuries,
            int heat, int falls, int attacks, String dimension, double x, double z,
            long when, float trace,Parents parents) {
    // Older saves omit parents or only contain a and b. Each birth copies
    // just those two slots from each parent, never an entire family tree.
    record Parents(String a,String b,String aa,String ab,String ba,String bb) {
        Parents(String a,String b){this(a,b,null,null,null,null);}
        static Parents of(Mind first,Mind second){
            Parents left=first.parents, right=second==null?null:second.parents;
            return new Parents(first.lineage,second==null?null:second.lineage,
                left==null?null:left.a,left==null?null:left.b,
                right==null?null:right.a,right==null?null:right.b);
        }
        // A missing ancestor (including a split's second parent) never matches.
        boolean includes(String id){
            return id!=null && (id.equals(a) || id.equals(b) || id.equals(aa)
                || id.equals(ab) || id.equals(ba) || id.equals(bb));
        }
        boolean overlaps(Parents other){
            return other.includes(a) || other.includes(b) || other.includes(aa)
                || other.includes(ab) || other.includes(ba) || other.includes(bb);
        }
    }
    boolean related(Mind other){
        return lineage.equals(other.lineage)
            || parents!=null && parents.includes(other.lineage)
            || other.parents!=null && other.parents.includes(lineage)
            || parents!=null && other.parents!=null && parents.overlaps(other.parents);
    }
    static Mind initial(String species,UUID uuid){
        return new Mind(species,uuid.toString(),1,uuid.hashCode(),0,0,0,0,"",0,0,0,0,null);
    }
    Mind asSpecies(String species){
        return new Mind(species,lineage,life,temperament,injuries,heat,falls,attacks,
            dimension,x,z,when,trace,parents);
    }
    Mind split(UUID uuid){
        return new Mind(species,uuid.toString(),1,temperament,0,0,0,0,"",0,0,0,0,
            Parents.of(this,null));
    }
    static Mind offspring(Mind first,Mind second,UUID uuid){
        if(!first.species.equals(second.species))throw new IllegalArgumentException("Different species");
        // Blend each trait independently, with 25-75% from each parent.
        // Sorting the two values keeps the result independent of caller order.
        int traits=0, seed=uuid.hashCode();
        for(int shift=0;shift<24;shift+=8){
            int a=(first.temperament>>>shift)&255, b=(second.temperament>>>shift)&255;
            double weight=.25+((seed>>>shift)&255)/510.0;
            int value=(int)Math.round(Math.min(a,b)+Math.abs(a-b)*weight);
            traits|=value<<shift;
        }
        return new Mind(first.species,uuid.toString(),1,traits,0,0,0,0,"",0,0,0,0,
            Parents.of(first,second));
    }
    float caution(){return (temperament & 255)/255f;}
    float curiosity(){return ((temperament>>>8)&255)/255f;}
    float social(){return ((temperament>>>16)&255)/255f;}
    Mind hurt(String kind, String dim,double px,double pz,long now) {
        boolean fire=switch(kind){
            case "lava","onFire","inFire","hotFloor","campfire" -> true;
            default -> false;
        };
        return new Mind(species,lineage,life,temperament,injuries+1,
            Math.min(12,heat+(fire?1:0)), Math.min(12,falls+("fall".equals(kind)?1:0)),
            Math.min(12,attacks+("mob".equals(kind)||"player".equals(kind)?1:0)),
            dim,px,pz,now,1,parents);
    }
    Mind successor(long now) {
        return new Mind(species,lineage,life+1,temperament,injuries,heat,falls,attacks,
            dimension,x,z,now,trace*.35f,parents);
    }
    double echo(String dim,double px,double pz,long now) {
        if(trace==0 || !dimension.equals(dim) || now<when)return 0;
        double dx=px-x,dz=pz-z;
        return trace*Math.max(0,1-(now-when)/2400.0)/(1+dx*dx+dz*dz);
    }
    double aversion(){return 2+caution()*2+Math.min(injuries,12)*.12;}
    String info(){
        return String.format(Locale.ROOT,
            "lineage=%s life=%d traits=%06x injuries=%d heat=%d falls=%d attacks=%d trace=%.3f",
            lineage,life,temperament&0xffffff,injuries,heat,falls,attacks,trace);
    }
}
