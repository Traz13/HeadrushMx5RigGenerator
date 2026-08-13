import { Badge } from '@renderer/components/ui/badge'
import { Tooltip, TooltipContent, TooltipTrigger } from '@renderer/components/ui/tooltip'

export function StatusBadge(): React.JSX.Element {
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <span>
          <Badge variant="secondary">MX5: Not Connected</Badge>
        </span>
      </TooltipTrigger>
      <TooltipContent>Hardware connection detection is planned but not implemented yet</TooltipContent>
    </Tooltip>
  )
}
