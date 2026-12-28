package nano;

import com.google.gson.Gson;
import java.util.UUID;

public class TransitionTest {
    public static void main(String[] args){
        Gson json=new Gson();
        var a=Mind.initial("tadpole",new UUID(0,1));
        var b=Mind.initial("tadpole",new UUID(0,2));
        var larva=Mind.offspring(a,b,new UUID(0,3))
            .hurt("mob","minecraft:overworld",20,-4,300).successor(400);
        var frog=larva.asSpecies("frog");
        assert frog.species().equals("frog");
        assert json.fromJson(json.toJson(frog),Mind.class).asSpecies("tadpole").equals(larva);
        assert frog.related(a) && frog.related(b);

        var slime=Mind.initial("slime",new UUID(0,4)).hurt("fall","world",3,5,200).successor(300);
        var child=slime.split(new UUID(0,5));
        var sibling=slime.split(new UUID(0,6));
        var unrelated=Mind.initial("slime",new UUID(0,7)).split(new UUID(0,8));
        assert !child.lineage().equals(slime.lineage()) && !child.lineage().equals(sibling.lineage());
        assert child.life()==1 && child.injuries()==0 && child.trace()==0;
        assert child.parents().a().equals(slime.lineage()) && child.parents().b()==null;
        assert child.related(slime) && child.related(sibling) && !child.related(unrelated);
        assert json.fromJson(json.toJson(child),Mind.class).equals(child);
        for(int count=2;count<=4;count++)for(int reserve=0;reserve<=Nutrition.MAX;reserve++){
            int balance=reserve,spent=Needs.MAX-reserve;
            for(int left=count;left>0;left--){
                int share=Transitions.share(balance,left);
                assert Math.abs(share-reserve/(double)count)<1;
                balance-=share;
                spent+=Transitions.share(Needs.MAX-spent,left);
                assert balance>=0 && spent<=Needs.MAX;
            }
            assert balance==0 && spent==Needs.MAX;
        }
        assert Transitions.share(12,0)==0;
        System.out.println("Conversion identity, split kinship and reserve conservation OK");
    }
}
