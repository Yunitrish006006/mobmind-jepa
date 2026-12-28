package nano;

import java.util.UUID;

public class NutritionTest {
    private static void reserve(){
        Nutrition empty=Nutrition.EMPTY;
        assert !empty.ready(9000) && empty.gain(-1)==empty && empty.gain(0)==empty;
        Needs hungry=new Needs(17,0);
        Nutrition almost=empty.gain(5982).gain(hungry.hunger()-hungry.bite().hunger());
        assert almost.reserve()==5999 && !almost.ready(100) && almost.spent(100)==almost;
        Nutrition enough=almost.gain(1);
        assert enough.ready(100) && enough.spent(100).reserve()==0;
        Nutrition full=enough.gain(Integer.MAX_VALUE);
        assert full.reserve()==12000 && full.gain(1)==full;
        Nutrition after=full.spent(100);
        assert after.reserve()==6000 && after.readyAt()==6100 && !after.ready(6099);
        assert after.spent(6099)==after && !after.gain(6000).ready(6099);
        assert after.ready(6100) && after.spent(6100).reserve()==0;
    }
    private static void relatives(){
        Mind a=Mind.initial("cow",new UUID(0,1)),b=Mind.initial("cow",new UUID(0,2));
        Mind c=Mind.initial("cow",new UUID(0,3)),d=Mind.initial("cow",new UUID(0,4));
        Mind child=Mind.offspring(a,b,new UUID(0,5));
        Mind reborn=child.hurt("fall","overworld",1,2,3).successor(100);
        assert !a.related(b) && a.related(a) && child.related(reborn);
        assert reborn.related(a) && b.related(reborn);
        assert reborn.related(Mind.offspring(b,a,new UUID(0,6)));
        assert reborn.related(Mind.offspring(c,a,new UUID(0,7)));
        assert !reborn.related(Mind.offspring(c,d,new UUID(0,8)));
        assert !d.related(reborn);
    }
    private static void grandparents(){
        Mind a=Mind.initial("cow",new UUID(0,1)),b=Mind.initial("cow",new UUID(0,2));
        Mind c=Mind.initial("cow",new UUID(0,3)),d=Mind.initial("cow",new UUID(0,4));
        Mind left=Mind.offspring(a,b,new UUID(0,5)),right=Mind.offspring(c,d,new UUID(0,6));
        Mind child=Mind.offspring(left,right,new UUID(0,7));
        for(Mind grandparent:new Mind[]{a,b,c,d}){
            assert child.related(grandparent) && grandparent.related(child);
        }
        Mind e=Mind.initial("cow",new UUID(0,8)),f=Mind.initial("cow",new UUID(0,9));
        Mind aunt=Mind.offspring(e,d,new UUID(0,10)); // right's half-sister
        Mind cousin=Mind.offspring(aunt,f,new UUID(0,11));
        assert aunt.related(child) && child.related(aunt);
        assert cousin.related(child) && child.related(cousin);
        assert !child.related(Mind.offspring(e,f,new UUID(0,12)));
        // d is beyond the two-generation window for the next generation.
        Mind g=Mind.initial("cow",new UUID(0,13)),h=Mind.initial("cow",new UUID(0,14));
        Mind next=Mind.offspring(child,g,new UUID(0,15));
        assert next.related(right) && !next.related(d) && !d.related(next);
        assert !next.related(Mind.offspring(cousin,h,new UUID(0,16)));
    }
    private static void inheritance(){
        Mind a=Mind.initial("cow",new UUID(0,0x00ff40))
            .hurt("lava","nether",12,4,20).successor(80);
        Mind b=Mind.initial("cow",new UUID(0,0xff0040))
            .hurt("fall","overworld",2,3,20).hurt("mob","overworld",3,4,30);
        UUID id=new UUID(0,0x00ff5d);
        Mind child=Mind.offspring(a,b,id);
        assert child.species().equals("cow") && child.life()==1 && child.lineage().equals(id.toString());
        // Parent slots identify the two participants in call order. Only the
        // inherited traits must be independent of who initiated courtship.
        Mind reversed=Mind.offspring(b,a,id);
        assert child.temperament()==0x40bf40 && reversed.temperament()==child.temperament();
        assert child.parents().equals(new Mind.Parents(a.lineage(),b.lineage()));
        assert reversed.parents().equals(new Mind.Parents(b.lineage(),a.lineage()));
        assert child.injuries()==0 && child.heat()==0 && child.falls()==0 && child.attacks()==0;
        assert child.dimension().isEmpty() && child.x()==0 && child.z()==0 && child.when()==0 && child.trace()==0;
        Mind sibling=Mind.offspring(a,b,new UUID(0,0xff005d));
        assert sibling.temperament()==0xbf4040 && !child.lineage().equals(sibling.lineage());
        Mind reborn=child.hurt("fall","overworld",5,6,30).successor(100);
        assert reborn.lineage().equals(child.lineage()) && reborn.life()==2;
        assert reborn.temperament()==child.temperament() && reborn.falls()==1;
    }
    public static void main(String[] args){
        reserve();
        relatives();
        grandparents();
        inheritance();
        System.out.println("Nutrition, cooldown, two-generation kinship and inherited traits OK");
    }
}
