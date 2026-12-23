package nano;

import java.util.concurrent.atomic.AtomicBoolean;

public final class SearchTest {
    public static void main(String[] args) throws InterruptedException {
        // Compare the lower bound used to exclude whole POI sections to
        // enumeration, including signed section edges and a 32-block radius.
        for(int section=-9;section<=9;section++){
            for(int coordinate=-192;coordinate<=192;coordinate++){
                int exact=Integer.MAX_VALUE;
                for(int k=0;k<16;k++)exact=Math.min(exact,Math.abs(coordinate-(section*16+k)));
                assert Villages.distance(coordinate,section)==exact;
                if(exact<=32)assert section>=((coordinate-32)>>4) && section<=((coordinate+32)>>4);
            }
        }

        assert FlatFloor.trustedRoot("fabric-api") && FlatFloor.trustedRoot("mc_jepa_nano");
        assert !FlatFloor.trustedRoot("fabric-api-addon") && !FlatFloor.trustedRoot("other");
        FlatFloor floor=new FlatFloor();
        assert !floor.select("unknown") && floor.select("verify") && floor.needsCheck();
        assert floor.select("off") && !floor.needsCheck();

        var sampled=new FlatFloor(new FloorCompatibility("sample","extra_mods"));
        assert sampled.select("auto") && !sampled.select("sample");
        for(int i=0;i<FlatFloor.WARMUP;i++)assert sampled.needsCheck();
        for(int window=0;window<20;window++){
            int checks=0;
            for(int i=0;i<FlatFloor.INTERVAL;i++){
                if(i==50){
                    assert sampled.select("on") && !sampled.needsCheck();
                    assert sampled.select("verify") && sampled.needsCheck();
                    assert sampled.select("auto");
                }
                if(sampled.needsCheck())checks++;
            }
            assert checks==1;
        }
        PathMemo memo=new PathMemo();
        assert !memo.active() && memo.enter() && memo.active();
        assert !memo.enter();
        AtomicBoolean shared=new AtomicBoolean();
        Thread other=new Thread(()->shared.set(memo.active()));
        other.start();
        other.join();
        assert !shared.get() && memo.active();
        memo.exit();
        assert !memo.active() && memo.enter();
        memo.exit();
        System.out.println("POI section bounds and scoped path search OK");
    }
}
