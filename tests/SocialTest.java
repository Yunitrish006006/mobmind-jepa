package nano;

import java.util.ArrayList;
import java.util.List;
import java.util.UUID;

public class SocialTest {
    private static UUID id(int value){return new UUID(0,value);}
    private static void rejected(Runnable operation){
        try{operation.run();throw new AssertionError("Invalid memory accepted");}
        catch(IllegalArgumentException expected){}
    }

    public static void main(String[] args){
        UUID self=id(0),peer=id(1),stranger=id(2);
        var initial=Social.EMPTY.encounter(self,peer,100);
        assert Social.EMPTY.encounter(self,self,100)==Social.EMPTY;
        assert initial.encounter(self,id(1),100)==initial;
        assert initial.encounter(self,id(1),119)==initial;
        assert initial.strength(peer,100)==1 && initial.strength(stranger,100)==0;
        var twice=initial.encounter(self,peer,120);
        var familiar=twice.encounter(self,id(1),140);
        assert twice.strength(peer,140)<Social.FAMILIAR;
        assert familiar.strength(peer,140)==Social.FAMILIAR;
        assert familiar.strength(peer,139)==0;
        assert familiar.strength(peer,339)==3;
        assert familiar.strength(peer,340)==2;
        assert familiar.strength(peer,739)==1;
        assert familiar.strength(peer,740)==0;
        assert familiar.strength(peer,Long.MAX_VALUE)==0;
        assert familiar.encounter(self,peer,740).strength(peer,740)==1;
        assert familiar.encounter(self,stranger,740).ties().size()==1;
        assert familiar.encounter(self,peer,340).strength(peer,340)==3;

        var full=familiar;
        for(int i=2;i<=Social.LIMIT;i++)full=full.encounter(self,id(i),140);
        var crowded=full.encounter(self,id(99),140);
        assert crowded.ties().size()==Social.LIMIT;
        assert crowded.strength(peer,140)==3 && crowded.strength(id(2),140)==0;
        assert crowded.strength(id(99),140)==1 && full.strength(id(99),140)==0;
        var stable=full;
        for(long now=160;now<=320;now+=20)
            for(int i=1;i<=Social.LIMIT;i++)stable=stable.encounter(self,id(i),now);
        assert stable.strength(peer,320)==Social.MAX;
        assert stable.encounter(self,id(99),320)==stable;
        assert stable.encounter(self,id(99),1520).ties().size()==1;

        var tie=new Social.Tie(peer,5,2);
        var list=new ArrayList<>(List.of(tie));
        var snapshot=new Social(list);
        list.clear();
        assert snapshot.strength(peer,5)==2;
        try{snapshot.ties().clear();throw new AssertionError("Mutable snapshot");}
        catch(UnsupportedOperationException expected){}
        rejected(()->new Social.Tie(peer,-1,1));
        rejected(()->new Social.Tie(peer,0,0));
        rejected(()->new Social.Tie(peer,0,Social.MAX+1));
        rejected(()->new Social(List.of(tie,new Social.Tie(peer,45,1))));
        for(int i=0;i<=Social.LIMIT;i++)list.add(new Social.Tie(id(i),1,1));
        rejected(()->new Social(list));

        var signal=new Social.Warning(200,45);
        assert !signal.audible(199,3,1,-1);
        assert !signal.audible(200,2,1,-1);
        assert !signal.audible(200,3,36.01,-1);
        assert signal.audible(214,3,36,-1);
        assert !signal.audible(214,3,36,200);
        assert !signal.audible(215,6,1,-1);
        assert !signal.expired(219) && signal.expired(220) && signal.expired(199);
        // Tick 1 accepts on the ground. The urgent tick 2 rescan happens
        // in mid-jump. It may neither lose the bearing nor accept a new one.
        assert Social.access(false,true)==Social.Access.FULL;
        var jumping=Social.access(false,false);
        assert jumping==Social.Access.RETAIN_ONLY;
        assert !jumping.retain(null,201);
        assert jumping.retain(signal,201) && jumping.retain(signal,219);
        assert !jumping.retain(signal,220);
        assert !Social.access(true,false).retain(signal,201);
        assert Social.access(true,false)==Social.Access.BLOCKED;
        assert Social.access(true,true)==Social.Access.BLOCKED;
        assert signal.yaw()==45;
        rejected(()->new Social.Warning(1,Float.NaN));
        System.out.println("social memory and warning tests passed");
    }
}
