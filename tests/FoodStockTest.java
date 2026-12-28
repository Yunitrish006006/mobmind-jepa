package nano;

import java.util.List;

public class FoodStockTest {
    private static void rejected(Runnable operation){
        try{operation.run();throw new AssertionError("Invalid food stock accepted");}
        catch(IllegalArgumentException expected){}
    }
    public static void main(String[] args){
        long pos=-1L,other=Long.MIN_VALUE;
        var stock=new FoodStock();
        for(long i=-10000;i<10000;i++){
            assert stock.available(i,0);
            assert stock.remaining(i,0)==12000;
        }
        assert stock.consume(pos,0,-1)==0 && stock.consume(pos,0,0)==0;
        assert stock.empty();

        // Two animals see a fresh patch, then compete on the same tick.
        assert stock.consume(pos,100,9001)==9001;
        assert stock.available(pos,100);
        assert stock.consume(pos,100,9001)==2999;
        assert stock.consume(pos,100,Integer.MAX_VALUE)==0;
        assert stock.remaining(pos,100)==0 && !stock.available(pos,100);
        assert stock.remaining(other,100)==12000;
        assert new FoodStock().remaining(pos,100)==12000;
        assert stock.consume(other,100,1)==1;
        assert stock.remaining(other,140)==11999;
        var saved=stock.snapshot();
        assert saved.size()==2;

        var restored=new FoodStock(saved);
        assert restored.remaining(pos,140)==0;
        assert restored.remaining(pos,141)==5;
        assert restored.expire(141) && restored.snapshot().size()==1;
        assert restored.remaining(other,141)==12000;
        assert restored.remaining(pos,739)==2995;
        assert !restored.available(pos,739) && restored.consume(pos,739,4000)==0;
        assert restored.available(pos,740) && restored.consume(pos,740,4000)==3000;
        assert restored.remaining(pos,780)==0;
        assert !restored.expire(2540); // a second depletion cancelled the old expiry
        assert restored.remaining(pos,3179)==11995;
        assert restored.expire(3180) && restored.empty();
        assert restored.remaining(pos,3180)==12000;
        assert saved.size()==2;
        assert stock.remaining(pos,2539)==11995;
        assert stock.remaining(pos,2540)==12000;
        assert stock.expire(Long.MAX_VALUE) && stock.empty();

        assert stock.consume(pos,20,1234)==1234;
        assert stock.consume(pos,60,1111)==1111;
        assert stock.remaining(pos,100)==9655 && stock.remaining(pos,101)==9660;
        assert stock.consume(pos,101,Integer.MAX_VALUE)==9660;
        assert stock.remaining(pos,101)==0;
        rejected(()->new FoodStock.Patch(pos,0,12000));
        rejected(()->new FoodStock.Patch(pos,0,-1));
        rejected(()->new FoodStock.Patch(pos,-1,0));
        rejected(()->new FoodStock(List.of(saved.get(0),saved.get(0))));

        // A full ledger never turns an exhausted site back into free food.
        var crowded=new FoodStock();
        for(int i=0;i<FoodStock.LIMIT;i++)assert crowded.consume(i,0,12000)==12000;
        assert !crowded.available(pos,0) && crowded.consume(pos,0,1)==0;
        assert crowded.consume(0,0,1)==0;
        assert crowded.consume(0,640,3000)==3000;
        assert crowded.expire(2440);
        assert crowded.snapshot().size()==1;
        assert crowded.available(pos,2440) && crowded.consume(pos,2440,1)==1;
        assert crowded.expire(3080) && crowded.empty();
        System.out.println("FoodStockTest passed");
    }
}
