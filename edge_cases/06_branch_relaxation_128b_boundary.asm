.text
.globl main
main:
    xorl %eax, %eax
    movl $1, %ecx

    # Short forward conditional jump (< 127 bytes, stays rel8)
    cmpl $0, %ecx
    je   near_fwd
    addl $1, %eax
    addl $2, %eax
near_fwd:

    # Forward conditional jump right across 127/128-byte boundary (relaxes rel8 -> rel32)
    testl %ecx, %ecx
    jnz   far_fwd_128

back_target:
    cmpl $3, %eax
    je   exit_prog

    # ~126 bytes of instructions + inner long jump to trigger cascade relaxation
    addl $0x11111111, %eax
    addl $0x22222222, %ebx
    addl $0x33333333, %edx
    addl $0x44444444, %esi
    addl $0x55555555, %edi
    cmpl $0, %ecx
    je   very_far_target
    addl $0x11111111, %eax
    addl $0x22222222, %ebx
    addl $0x33333333, %edx
    addl $0x44444444, %esi
    addl $0x55555555, %edi
    addl $0x11111111, %eax
    addl $0x22222222, %ebx
    addl $0x33333333, %edx
    addl $0x44444444, %esi
    addl $0x55555555, %edi
    addl $0x11111111, %eax
    addl $0x22222222, %ebx
    addl $0x33333333, %edx
    addl $0x44444444, %esi

far_fwd_128:
    incl %eax
    # Short backward conditional jump (stays rel8)
    cmpl $1, %eax
    je   short_back_loop
    jmp  after_short_back
short_back_loop:
    incl %eax
    cmpl $2, %eax
    jl   short_back_loop
after_short_back:
    addl $0x12345678, %ebx
    addl $0x12345678, %edx
    addl $0x12345678, %esi
    addl $0x12345678, %edi
    addl $0x12345678, %ebx
    addl $0x12345678, %edx
    # Backward unconditional jump > 128 bytes (relaxes to E9 rel32)
    jmp  back_target

very_far_target:
    movl $42, %eax
    # Backward conditional jump > 128 bytes (relaxes to 0F 85 rel32)
    testl %eax, %eax
    jnz   back_target

exit_prog:
    movl $1, %eax
    xorl %ebx, %ebx
    int  $0x80
